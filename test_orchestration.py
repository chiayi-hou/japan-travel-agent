"""Offline tests for nonstop/return-token handling and budget-aware, terminating orchestration. No network or paid calls."""
import asyncio, json, os
os.environ['FLIGHT_MODE'] = 'mock'; os.environ['HOTEL_MODE'] = 'mock'
from datetime import date, timedelta
from types import SimpleNamespace as NS
from agents.tool_context import ToolContext
import orchestrator
from orchestrator import dispatch_research
from pipeline import format_findings
from research_agents.specialists import researcher
from runtime import research_state as RS
from runtime.research_state import ResearchState, budget_blocked
from runtime.findings import compact, split_trailer
from runtime.metrics import collect
from tools import flights
from travel_context import TravelContext
import instructions as I

D = lambda n: str(date.today() + timedelta(days=n))

# ---------- flights: nonstop + round-trip handling ----------
def two_segment_data():
    seg = lambda a, b: {'airline': 'X', 'flight_number': 'X1', 'departure_airport': {'id': a, 'time': f'{D(60)} 08:00'}, 'arrival_airport': {'id': b, 'time': f'{D(60)} 12:00'}}
    return {'best_flights': [{'price': 500, 'flights': [seg('TPE', 'HND')], 'departure_token': 'T-direct'},
                             {'price': 380, 'flights': [seg('TPE', 'ICN'), seg('ICN', 'HND')], 'departure_token': 'T-conn'}]}

def test_nonstop_is_computed_from_segments_not_the_filter():
    seen = []
    orig = flights._request
    flights._request = lambda p: (seen.append(dict(p)) or two_segment_data(), {'mode': 'live', 'retrieved_at': 't'})
    try:
        r = flights._flights('TPE,TSA', 'HND,NRT', D(60), D(67), stops=flights.NONSTOP)
    finally:
        flights._request = orig
    assert seen[0]['stops'] == 1 and seen[0]['departure_id'] == 'TPE,TSA' and seen[0]['arrival_id'] == 'HND,NRT'      # 1 = nonstop only, both airports of each city
    assert [o['nonstop'] for o in r['options']] == [True, False]                                                       # a connecting flight is never labelled nonstop
    assert r['nonstop_requested'] and (r['nonstop_count'], r['connecting_count']) == (1, 1)
    cal = flights._calendar('TPE', 'HND', D(60), D(66), 7, stops=1)
    assert 'not documented' in cal['nonstop_filter']                                                                   # calendar filter is not claimed as verified

def test_return_search_restores_original_search():
    seen = []
    orig = flights._request
    def fake(p):
        seen.append(dict(p)); return two_segment_data(), {'mode': 'live', 'retrieved_at': 't'}
    flights._request = fake
    try:
        r1 = flights._flights('TPE', 'HND', D(60), D(67), stops=1)
        # the model mistakenly reverses the route and changes the filter; the backend ignores that
        r2 = flights._flights('HND', 'TPE', D(60), D(67), stops=0, departure_token='T-direct')
        try: flights._flights('TPE', 'HND', D(60), D(67), departure_token='never-issued'); bad = None
        except ValueError as e: bad = str(e)
    finally:
        flights._request = orig
    ret = seen[1]
    assert (ret['departure_id'], ret['arrival_id'], ret['outbound_date'], ret['return_date'], ret['type'], ret['stops'], ret['departure_token']) == ('TPE', 'HND', D(60), D(67), 1, 1, 'T-direct')
    assert r1['price_basis'].startswith('round_trip_quote') and r2['stage'] == 'return_options' and r2['price_basis'].startswith('round_trip_total')
    assert 'departure_id' in r2['params_restored_from_outbound_search'] and bad and 'Unknown departure_token' in bad
    assert len(seen) == 2                                                                                              # the invalid token never reached the provider

# ---------- runtime controls ----------
def mk(): return ResearchState(trip=TravelContext())
class Ctx: agent = NS(name='Booking Agent · 1')

def invoke(st, name, params, calls=None):
    async def original(ctx, raw):
        (calls if calls is not None else []).append(name)
        return json.dumps({'status': 'ok', 'n': len(raw)})
    return json.loads(asyncio.run(st.invoke(name, original, Ctx, json.dumps(params))))

def test_exhausted_tool_is_never_called_again():
    st, calls = mk(), []
    st.paid_counts['search_flight_calendar'] = RS.PAID_LIMITS['search_flight_calendar']
    r = invoke(st, 'search_flight_calendar', {'start_date': D(60)}, calls)
    assert r['status'] == 'budget_exceeded' and 'search_flight_calendar' in st.exhausted and not calls
    r = invoke(st, 'search_flight_calendar', {'start_date': D(61), 'end_date': D(70)}, calls)                          # slightly different parameters
    assert r['reason'] == 'tool_exhausted_this_request' and not calls and st.blocked_calls == 2

def test_provider_budget_error_marks_tool_exhausted_but_other_errors_do_not():
    assert budget_blocked(json.dumps({'error': 'Local daily flight request budget exhausted.'}))
    assert budget_blocked(json.dumps({'status': 'error', 'message': 'Local hotel search budget reached. Reuse results'}))
    assert not budget_blocked(json.dumps({'error': 'SerpApi HTTP 400; no automatic retry.'}))                         # provider error
    assert not budget_blocked(json.dumps({'status': 'ok', 'hotels': []}))                                             # genuine empty result
    assert not budget_blocked(json.dumps({'status': 'budget_exceeded', 'reason': 'reserved_for_return_legs'}))        # allocation, not exhaustion
    st = mk()
    async def original(ctx, raw): return json.dumps({'error': 'Local daily flight request budget exhausted.'})
    asyncio.run(st.invoke('search_flights', original, Ctx, json.dumps({'outbound_date': D(60)})))
    assert 'search_flights' in st.exhausted

def test_cached_results_still_reused_after_exhaustion():
    st, calls = mk(), []
    p = {'check_in': D(30), 'check_out': D(32), 'keyword': '横浜'}
    invoke(st, 'search_japan_hotels', p, calls); st.exhausted.add('search_japan_hotels')
    r = invoke(st, 'search_japan_hotels', p, calls)
    assert r['status'] == 'ok' and len(calls) == 1 and st.duplicates_avoided == 1                                     # served from this request's earlier result

def test_hotel_budget_is_spread_across_stay_windows():
    st, calls = mk(), []
    for kw in ('横浜', '横浜駅', '関内'):
        r = invoke(st, 'search_japan_hotels', {'check_in': D(30), 'check_out': D(32), 'keyword': kw}, calls)
    assert r['reason'] == 'hotel_window_allocation' and len(calls) == 2                                               # third property for one window refused
    assert invoke(st, 'search_japan_hotels', {'check_in': D(32), 'check_out': D(37), 'keyword': '池袋'}, calls)['status'] == 'ok'   # other segment still priced

def test_near_duplicate_web_search_is_reused_across_agents():
    st, calls = mk(), []
    invoke(st, 'search_web', {'query': 'Sunshine City Prince Hotel airport limousine bus Narita stop'}, calls)
    r = invoke(st, 'search_web', {'query': 'airport limousine bus Narita Sunshine City Prince Hotel stop'}, calls)
    assert r['status'] == 'ok' and len(calls) == 1 and st.duplicates_avoided == 1

def test_budget_report_comes_from_runtime_state_and_reaches_lead():
    st = mk(); st.paid_counts.update({'search_flights': 4, 'search_japan_hotels': 1}); st.exhausted.add('search_flights'); st.collabo_attempts = 3
    rep = st.budget_report()
    assert 'detailed flight searches: 0 left (EXHAUSTED' in rep and 'hotel searches: 3 left' in rep and 'Collabo Cafe searches: 5 left' in rep and 'Google Search: 5 left' in rep
    lead = I.lead_instructions(NS(context=st), None)
    assert 'Remaining research budget' in lead and 'detailed flight searches: 0 left' in lead

# ---------- dispatch: budget-aware delegation, termination, reuse ----------
class FakeRunner:
    calls = []; active = peak = 0; reply = 'facts\nUNRESOLVED: none\nFURTHER_RESEARCH: not_useful'
    @classmethod
    async def run(cls, agent, prompt, **kw):
        cls.calls.append((agent, prompt)); cls.active += 1; cls.peak = max(cls.peak, cls.active)
        await asyncio.sleep(0.03); cls.active -= 1
        return NS(final_output=cls.reply)

def dispatch(tasks, st=None, gap=''):
    orchestrator.Runner = FakeRunner
    st = st or mk(); st.hooks = NS(tool_calls=[])
    raw = json.dumps({'tasks': tasks, 'unresolved_gap': gap})
    out = asyncio.run(dispatch_research.on_invoke_tool(ToolContext(context=st, tool_name='dispatch_research', tool_call_id='t', tool_arguments=raw), raw))
    return st, json.loads(out)

FLIGHT_TASK = {'specialty': 'booking', 'task': 'Round-trip nonstop flights TPE,TSA to HND,NRT, flight calendar first, Dec 2026'}
HOTEL_TASK = {'specialty': 'booking', 'task': 'Hotel prices in Yokohama check-in Dec 17 check-out Dec 19'}

def reset(): FakeRunner.calls = []; FakeRunner.active = FakeRunner.peak = 0; FakeRunner.reply = 'facts\nUNRESOLVED: none\nFURTHER_RESEARCH: not_useful'

def test_task_needing_exhausted_tool_is_rejected_before_any_agent_starts():
    reset(); st = mk(); st.exhausted.update({'search_flight_calendar', 'search_flights'})
    st, out = dispatch([FLIGHT_TASK], st)
    assert out['results'][0]['status'] == 'rejected' and not FakeRunner.calls and st.rounds == 0 and st.termination_reason == 'budget_exhausted'
    assert 'exhausted' in out['results'][0]['error']

def test_mixed_task_runs_with_unavailable_note():
    reset(); st = mk(); st.exhausted.update({'search_flight_calendar', 'search_flights'})
    st, out = dispatch([{'specialty': 'booking', 'task': 'Flight prices and hotel prices in Yokohama Dec 17-19'}], st)
    assert len(FakeRunner.calls) == 1 and 'Unavailable: flight searches are exhausted' in FakeRunner.calls[0][1]

def test_one_round_is_enough_when_evidence_is_sufficient():
    reset(); st, out = dispatch([FLIGHT_TASK, HOTEL_TASK])
    assert st.rounds == 1 and st.termination_reason == 'sufficient_evidence' and 'Output DONE' in out['next_step']
    st2, out2 = dispatch([{'specialty': 'conditions', 'task': 'Historical weather Tokyo Dec 2026'}], st, gap='Missing weather detail for Dec 20')   # follow-up not justified
    assert 'not useful' in out2['error'] and st.rounds == 1 and len(FakeRunner.calls) == 2

def test_second_round_needs_specific_gap_and_new_work():
    reset(); FakeRunner.reply = 'partial\nUNRESOLVED: return fare for Dec 20-27 missing\nFURTHER_RESEARCH: useful'
    st, out = dispatch([FLIGHT_TASK])
    assert 'A further round is allowed' in out['next_step']
    _, o = dispatch([HOTEL_TASK], st, gap='')
    assert 'unresolved_gap' in o['error'] and st.rounds == 1                                                            # no gap, no round
    _, o = dispatch([FLIGHT_TASK], st, gap='return fare for Dec 20-27 missing')
    assert o['results'][0]['status'] == 'rejected' and 'Duplicates' in o['results'][0]['error'] and st.rounds == 1 and st.duplicates_avoided == 1
    _, o = dispatch([HOTEL_TASK], st, gap='Yokohama hotel price for the fixed Dec 17-19 stay is missing')
    assert st.rounds == 2 and o['results'][0]['status'] == 'completed'
    assert 'Evidence already collected' in FakeRunner.calls[-1][1] and 'partial' in FakeRunner.calls[-1][1]            # earlier evidence is handed over, not re-searched

def test_round_limit_is_a_safety_stop_not_a_target():
    reset(); st, out = dispatch([FLIGHT_TASK]); assert st.rounds == 1 and st.tasks == 1                                   # nothing forces a second round
    st.rounds = RS.MAX_ROUNDS
    _, o = dispatch([HOTEL_TASK], st, gap='something specific is missing here')
    assert 'limit' in o['error'].lower() and st.termination_reason

def test_single_owner_for_transport_and_prices():
    reset()
    _, out = dispatch([{'specialty': 'booking', 'task': 'Find the airport limousine bus stop for Sunshine City Prince Hotel'}])
    assert out['results'][0]['status'] == 'rejected' and 'conditions' in out['results'][0]['error']
    _, out = dispatch([{'specialty': 'conditions', 'task': 'Flight prices from TPE to HND'}])
    assert out['results'][0]['status'] == 'rejected' and 'booking' in out['results'][0]['error']

def test_independent_research_still_runs_in_parallel():
    reset()
    st, out = dispatch([FLIGHT_TASK, HOTEL_TASK, {'specialty': 'conditions', 'task': 'Airport limousine bus from Narita to Ikebukuro'}])
    assert FakeRunner.peak == 3 and [r['status'] for r in out['results']] == ['completed'] * 3

# ---------- compact findings / partial results / tokens ----------
def test_partial_results_survive_errors_in_compact_findings():
    cal = {'name': 'search_flight_calendar', 'agent': 'Booking Agent · 1', 'status': 'ok', 'args': {}, 'result': json.dumps({'mode': 'live', 'currency': 'USD', 'travelers': {'adults': 2, 'children': 0}, 'price_basis': 'round_trip_for_this_date_pair', 'retrieved_at': 'T1',
            'query': {'departure_id': 'TPE', 'arrival_id': 'HND', 'date_range_start': D(60), 'date_range_end': D(66)}, 'prices': [{'outbound_date': D(60), 'return_date': D(67), 'price': 410}]})}
    bad = {'name': 'search_flights', 'agent': 'Booking Agent · 1', 'status': 'budget_exceeded', 'args': {}, 'result': json.dumps({'status': 'budget_exceeded', 'reason': 'tool_exhausted_this_request'})}
    err = {'name': 'search_japan_hotels', 'agent': 'Booking Agent · 1', 'status': 'error', 'args': {}, 'result': json.dumps({'status': 'error', 'message': 'Apify HTTP 500'})}
    f = compact('Booking Agent · 1', 'booking', '', 'flights and hotels', 'completed', 'Cheapest pair found.\nUNRESOLVED: detailed options\nFURTHER_RESEARCH: useful', [cal, bad, err])
    assert f['further_research'] == 'useful' and f['unresolved'] == 'detailed options' and f['findings'] == 'Cheapest pair found.'
    assert f['evidence'] and f"{D(60)}->{D(67)} 410" in f['evidence'][0] and 'USD' in f['evidence'][0] and 'travelers {\'adults\': 2' in f['evidence'][0]   # exact price, currency, travelers, basis kept
    assert f['blocked_tools'][0]['tool'] == 'search_flights' and f['tool_errors'][0]['error'].startswith('Apify HTTP 500')
    text = format_findings([f])
    assert '410' in text and 'Blocked by budget: search_flights' in text and 'Tool errors' in text and 'search_flight_calendar' not in text.split('Exact evidence')[0]
    assert split_trailer('x') == ('x', '', 'unknown')

def test_researcher_tools_and_instructions_match_the_task():
    flights_only = {t.name for t in researcher('booking', '1', FLIGHT_TASK['task']).tools}
    assert {'search_flight_calendar', 'search_flights'} <= flights_only and not ({'search_japan_hotels', 'search_web', 'run_sql'} & flights_only)   # no Google as a price substitute
    hotels_only = {t.name for t in researcher('booking', '2', HOTEL_TASK['task']).tools}
    assert 'search_japan_hotels' in hotels_only and not ({'search_flights', 'search_flight_calendar', 'search_web'} & hotels_only)
    assert {t.name for t in researcher('booking', '3').tools} >= {'search_flights', 'search_japan_hotels'}
    assert not ({'run_sql', 'search_web'} & {t.name for t in researcher('booking', '3').tools})
    assert {t.name for t in researcher('conditions', '4', 'SQL-only historical room occupancy and accommodation price index').tools} == {'read_mappings','get_enum_values','run_sql','compare_monthly_accommodation'}
    assert len(I.specialist_instructions('booking', FLIGHT_TASK['task'])) < len(I.specialist_instructions('booking'))
    assert 'Hotel Search' not in I.specialist_instructions('booking', FLIGHT_TASK['task']) and 'NONSTOP ONLY' in I.specialist_instructions('booking', FLIGHT_TASK['task'])

def test_prompt_sizes_and_writer_has_no_tool_instructions():
    st = mk(); ctx = NS(context=st)
    lead, writer = I.lead_instructions(ctx, None), I.writer_instructions(ctx, None)
    assert len(lead) < 9500 and len(writer) < 9500                                                                    # was ~17.4k and ~14.2k
    assert 'Hotel Search' not in lead and 'search_flights' not in writer and 'Do not call tools' not in writer and 'Flight Search' not in lead
    st.findings = [{'specialty': 'booking', 'status': 'completed'}]
    assert 'Travel options and costs' in I.writer_instructions(ctx, None) and 'Event discovery output' not in I.writer_instructions(ctx, None)

def test_metrics_record_budget_blocks_duplicates_and_termination():
    st = mk(); st.blocked_calls, st.duplicates_avoided, st.rounds = 3, 2, 1; st.exhausted.add('search_flights'); st.stop('budget_exhausted')
    m = collect(st, NS(usage={}, tool_calls=[], web_usage=[], elapsed={}), 0, False)
    assert (m['budget_blocked_calls'], m['duplicate_calls_avoided'], m['termination_reason'], m['exhausted_tools'], m['rounds']) == (3, 2, 'budget_exhausted', ['search_flights'], 1)

if __name__ == '__main__':
    for f in [v for k, v in sorted(globals().items()) if k.startswith('test_')]:
        f(); print('PASS', f.__name__)
