"""Registration, orchestration and scripted-model flow tests. Run: uv run python test_agent_flow.py

What this proves (deterministic, offline):
  Level 1  the actual Agent instances contain the expected tools, and the real LiteLLM request carries them.
  Level 2  dispatch -> researcher Runner -> source tools -> results -> Lead, with events emitted live.
  Level 3a (scripted) the full app path for the five prompts. The *model's decisions are scripted*, so this
           tests our wiring and gating, NOT Gemini's tool selection. Live behavior: scripts/live_smoke.py.
Flights/hotels run in their built-in mock modes; weather and Collabo Cafe HTTP are replaced by fixtures."""
import asyncio, json, os, tempfile, uuid
os.environ.update(FLIGHT_MODE='mock', HOTEL_MODE='mock', WEB_SEARCH_MODE='mock',
                  TRAVEL_METRICS_PATH=os.path.join(tempfile.mkdtemp(), 'm.jsonl'),
                  HOTEL_CACHE_DB=os.path.join(tempfile.mkdtemp(), 'h.sqlite3'))
import litellm
from litellm import ModelResponse
from litellm.types.utils import Choices, Message, ChatCompletionMessageToolCall, Function, Usage
import app as app_module
from app import execute_chat, ChatRequest
import runtime.diagnostics as diagnostics
import tools.collabo_cafe as cc
import tools.weather as weather
from orchestrator import build_lead
from research_agents.specialists import researcher
from runtime.progress_hooks import ProgressHooks, TOOL_ERROR_PREFIX
from runtime.followup import needs_research
from types import SimpleNamespace
from travel_context import TravelContext

app_module.SESSIONS_DB = os.path.join(tempfile.mkdtemp(), 's.db')
LEAD_PROMPT = {  # user prompt -> tasks the scripted Lead dispatches
    'スパリク': [{'specialty': 'activity', 'keyword': 'スパリク', 'task': 'Search Collabo Cafe for announced events'}],
    'historical weather': [{'specialty': 'conditions', 'keyword': '', 'task': 'Historical weather Tokyo April vs May 2027'}],
    'round-trip flights': [{'specialty': 'booking', 'keyword': '', 'task': 'Round trip JFK-HND 2027-05-14 to 2027-05-22'}],
    'Find hotels': [{'specialty': 'booking', 'keyword': '', 'task': 'Hotels in Ikebukuro 2027-05-15 to 2027-05-22'}],
    'weather forecast': [{'specialty': 'conditions', 'keyword': '', 'task': 'FORECAST weather Tokyo next 3 days'}],
    'COMBINED': [{'specialty': 'activity', 'keyword': 'ブルーロック', 'task': 'Announced events Tokyo Jan 2027'},
                 {'specialty': 'conditions', 'keyword': '', 'task': 'Historical weather Tokyo January'},
                 {'specialty': 'booking', 'keyword': '', 'task': 'Flights JFK-HND Jan 2027'}],
}
SPECIALIST_CALL = {  # tool set marker -> (tool, args)
    'search_collabo_cafe': ('search_collabo_cafe', {'keyword': 'スパリク'}),
    'analyze_historical_weather': ('analyze_historical_weather', {'latitude': 35.68, 'longitude': 139.69, 'start_date': '2027-04-01', 'end_date': '2027-04-30', 'years': 2}),
}
captured = []
lead_skip_first = 0   # number of Lead first-turns that skip dispatch (simulates a model ignoring the routing note)
lead_calls_seen = 0

def tc(i, name, args): return ChatCompletionMessageToolCall(id=i, type='function', function=Function(name=name, arguments=json.dumps(args)))
def resp(content=None, calls=None):
    return ModelResponse(choices=[Choices(index=0, finish_reason='tool_calls' if calls else 'stop', message=Message(role='assistant', content=content, tool_calls=calls))],
                         usage=Usage(prompt_tokens=1, completion_tokens=1, total_tokens=2))
def text_of(messages): return json.dumps(messages, ensure_ascii=False)
FINAL = json.dumps({'reply': 'final synthesis', 'workspace_action': 'keep', 'blocks': [], 'context_changes': []})

async def fake_llm(**kw):
    global lead_calls_seen
    captured.append(kw)
    await asyncio.sleep(0.02)
    names = [t['function']['name'] for t in kw.get('tools') or []]
    msgs = kw['messages']; last = msgs[-1]
    system = text_of(msgs[:1])
    if not names and 'extract calendar items' in system:               # calendar extractor
        if 'EXTRACT-FAIL' in text_of(msgs): raise RuntimeError('boom')
        return resp(content=json.dumps({'items': [
            {'title': 'Flight JFK to HND', 'kind': 'flight', 'source_field': 'confirmed_bookings', 'start_date': '2027-05-14', 'end_date': ''},
            {'title': 'Hotel', 'kind': 'hotel', 'source_field': 'confirmed_bookings', 'start_date': '2027-05-15', 'end_date': '2027-05-22'},
            {'title': 'No date', 'kind': 'other', 'source_field': 'existing_plans', 'start_date': 'sometime', 'end_date': ''},
            {'title': 'Backwards', 'kind': 'other', 'source_field': 'existing_plans', 'start_date': '2027-06-05', 'end_date': '2027-06-01'}]}))
    if not names:                                                      # Writer: no tools, structured output
        if 'CAL-OPS' in text_of(msgs[-1:]):
            return resp(content=json.dumps({'reply': 'removed', 'workspace_action': 'keep', 'blocks': [], 'context_changes': [], 'calendar_changes': [
                {'action': 'remove', 'ids': ['eabc', 'ehallucinated']}, {'action': 'add', 'title': 'Dinner', 'start_date': '2027-01-12', 'end_date': ''},
                {'action': 'add', 'title': 'Bad date', 'start_date': 'soon'}]}))
        if 'OPT-OPS' in text_of(msgs[-1:]):
            return resp(content=json.dumps({'reply': 'Two options compared; see the Workspace.', 'workspace_action': 'keep', 'blocks': [], 'context_changes': [], 'calendar_changes': [], 'options': [
                {'title': 'A', 'costs': [{'label': 'Round trip', 'category': 'flight', 'basis': 'round_trip', 'unit_amount': 1200, 'currency': 'USD', 'status': 'verified'},
                                         {'label': 'Bus', 'category': 'airport_transfer', 'basis': 'fixed', 'status': 'missing'}]}]}))
        return resp(content=FINAL)
    if 'dispatch_research' in names:                                   # Lead: plain-text DONE / question
        if last.get('role') == 'tool': return resp(content='DONE')
        lead_calls_seen += 1
        if lead_calls_seen <= lead_skip_first: return resp(content='DONE')
        user = next(m for m in reversed(msgs) if m['role'] == 'user')['content']
        user = user if isinstance(user, str) else json.dumps(user, ensure_ascii=False)
        if 'CLARIFY' in user: return resp(content='Which dates would you like to travel?')
        for key, tasks in sorted(LEAD_PROMPT.items(), key=lambda kv: kv[0] != 'COMBINED'):
            if key in user: return resp(calls=[tc('L-' + key[:3], 'dispatch_research', {'tasks': tasks})])
        return resp(content='DONE')                                    # e.g. summarize preferences: no tools
    if last.get('role') == 'tool': return resp(content='findings: ' + str(last.get('content'))[:80])   # specialist
    task = text_of(msgs)
    if 'search_collabo_cafe' in names: call = SPECIALIST_CALL['search_collabo_cafe']
    elif 'get_weather_forecast' in names and 'FORECAST' in task:
        from datetime import datetime, timedelta; from zoneinfo import ZoneInfo
        t0 = datetime.now(ZoneInfo('Asia/Tokyo')).date()
        call = ('get_weather_forecast', {'latitude': 35.68, 'longitude': 139.69, 'start_date': t0.isoformat(), 'end_date': (t0 + timedelta(2)).isoformat()})
    elif 'analyze_historical_weather' in names: call = SPECIALIST_CALL['analyze_historical_weather']
    elif 'search_japan_hotels' in names and 'Hotels in Ikebukuro' in task:
        call = ('search_japan_hotels', {'keyword': '池袋', 'check_in': '2027-05-15', 'check_out': '2027-05-22'})
    else: call = ('search_flights', {'departure_id': 'JFK', 'arrival_id': 'HND', 'outbound_date': '2027-05-14', 'return_date': '2027-05-22'})
    return resp(calls=[tc('S-' + call[0][:6], *call)])
litellm.acompletion = fake_llm

def fake_collabo(*a, **k): return {'status': 'ok', 'articles': [{'article_url': 'https://collabo-cafe.com/events/collabo/x/', 'title_ja': 'スパリク', 'links': []}], 'keyword_ja': a[3] if len(a) > 3 else k.get('keyword', '')}
cc._search = fake_collabo
def fake_weather(url, params):
    from datetime import date, timedelta
    s, e = date.fromisoformat(params['start_date']), date.fromisoformat(params['end_date'])
    days = [(s + timedelta(d)).isoformat() for d in range((e - s).days + 1)]
    fields = params['daily'].split(',')
    f = {k: ([61] * len(days) if k == 'weather_code' else [20.0] * len(days) if k == 'precipitation_probability_max' else [10.0] * len(days)) for k in fields}
    return {'daily': {'time': days, **f}, 'latitude': 35.7, 'longitude': 139.7, 'elevation': 40}
weather._request = fake_weather

def run(prompt, session=None, calendar=None, evidence=None):
    captured.clear(); events = []
    resp_ = asyncio.run(execute_chat(ChatRequest(message=prompt, session_id=session or uuid.uuid4(), calendar=calendar or [], evidence=evidence or {}), events.append))
    return events, resp_
def idx(events, pred): return next(i for i, e in enumerate(events) if pred(e))

# ---------------- Level 1: registration ----------------
def test_level1_registration():
    lead = build_lead()
    assert [t.name for t in lead.tools] == ['dispatch_research'] and lead.tools[0].__class__.__name__ == 'FunctionTool'
    assert lead.tools[0].params_json_schema['properties']['tasks']
    tools = diagnostics.registered_tools()
    assert tools['Writer'] == [] and tools['Lead Agent'] == ['dispatch_research']
    act, book, cond = (set(tools[n]) for n in ('Activity Agent', 'Booking Agent', 'Conditions Agent'))
    assert 'search_collabo_cafe' in act and 'search_web' not in act
    assert {'search_flights', 'search_flight_calendar', 'search_japan_hotels'} <= book
    assert {'analyze_historical_weather', 'get_weather_forecast', 'run_sql', 'read_mappings', 'search_web'} <= cond
    assert diagnostics.problems(tools) == []
    # diagnostic text is derived from live Agent objects
    report = diagnostics.report()
    for n in set(sum(tools.values(), [])): assert n in report

def test_level1_request_carries_tools():
    run('What are some announced スパリク events?')
    lead_req = next(c for c in captured if 'dispatch_research' in [t['function']['name'] for t in c.get('tools') or []])
    fn = next(t for t in lead_req['tools'] if t['function']['name'] == 'dispatch_research')['function']
    assert 'tasks' in fn['parameters']['properties']
    act_req = next(c for c in captured if 'search_collabo_cafe' in [t['function']['name'] for t in c.get('tools') or []])
    assert 'search_web' not in [t['function']['name'] for t in act_req['tools']]

# ---------------- Level 2: orchestration + live events ----------------
def test_level2_event_flow_and_results():
    ev, r = run('What are some announced スパリク events?')
    order = [
        idx(ev, lambda e: e['type'] == 'run_started'),
        idx(ev, lambda e: e['type'] == 'agent_started' and e['agent'] == 'Lead Agent'),
        idx(ev, lambda e: e['type'] == 'tool_started' and e['tool'] == 'dispatch_research'),
        idx(ev, lambda e: e['type'] == 'task_assigned'),
        idx(ev, lambda e: e['type'] == 'agent_started' and e['agent'].startswith('Activity')),
        idx(ev, lambda e: e['type'] == 'tool_started' and e['tool'] == 'search_collabo_cafe'),
        idx(ev, lambda e: e['type'] == 'tool_completed' and e['tool'] == 'search_collabo_cafe'),
        idx(ev, lambda e: e['type'] == 'agent_completed' and e['agent'].startswith('Activity')),
        idx(ev, lambda e: e['type'] == 'tool_completed' and e['tool'] == 'dispatch_research'),
        idx(ev, lambda e: e['type'] == 'agent_completed' and e['agent'] == 'Lead Agent'),
        idx(ev, lambda e: e['type'] == 'agent_started' and e['agent'] == 'Writer'),
        idx(ev, lambda e: e['type'] == 'agent_completed' and e['agent'] == 'Writer')]
    assert order == sorted(order), order
    ds = next(e for e in ev if e['type'] == 'tool_started' and e['tool'] == 'dispatch_research')
    assert ds['agent'] == 'Lead Agent' and ds['args']['tasks'][0]['keyword'] == 'スパリク'      # exact args at call time
    dc = next(e for e in ev if e['type'] == 'tool_completed' and e['tool'] == 'dispatch_research')
    assert dc['id'] == ds['id'] and 'findings' in dc['result'] and dc['duration_ms'] is not None  # full findings returned to Lead
    sc = next(e for e in ev if e['type'] == 'tool_started' and e['tool'] == 'search_collabo_cafe')
    assert sc['args'] == {'keyword': 'スパリク', 'location': '', 'start_date': '', 'end_date': '', 'max_results': 4, 'event_type': 'any'} or sc['args']['keyword'] == 'スパリク'
    assert r.response == 'final synthesis'
    assert {(c['agent'], c['name']) for c in r.tool_calls} == {('Lead Agent', 'dispatch_research'), (ev[idx(ev, lambda e: e['type'] == 'task_assigned')]['agent'], 'search_collabo_cafe')}
    assert not any(c['name'] == 'search_web' for c in r.tool_calls)

def test_level2_parallel_interleaving():
    ev, r = run('COMBINED: anime events, historical weather and flights')
    first_done = idx(ev, lambda e: e['type'] == 'agent_completed' and not e['agent'].startswith('Lead'))
    started = {e['agent'] for e in ev[:first_done] if e['type'] == 'agent_started' and not e['agent'].startswith('Lead')}
    assert len(started) == 3, started                                  # all three researchers running before any finished
    ids = [(e['agent'], e['id']) for e in ev if e['type'] == 'tool_started']
    assert len(ids) == len(set(ids))                                    # stable, distinct (agent, call id)
    assert {c['name'] for c in r.tool_calls} >= {'dispatch_research', 'search_collabo_cafe', 'analyze_historical_weather', 'search_flights'}

def test_level2_errors_are_visible():
    orig = cc._search
    cc._search = lambda *a, **k: (_ for _ in ()).throw(ConnectionError('boom'))
    try: ev, r = run('What are some announced スパリク events?')
    finally: cc._search = orig
    done = next(e for e in ev if e['type'] == 'tool_completed' and e['tool'] == 'search_collabo_cafe')
    assert done['status'] == 'error' and 'boom' in done['result']        # failure is a visible error, not an empty finding
    # SDK-converted exceptions arrive as a plain string and must not be shown as normal returns
    events = []; h = ProgressHooks(events.append)
    ctx = SimpleNamespace(tool_call_id='x', tool_arguments='{}'); ag = SimpleNamespace(name='A'); t = SimpleNamespace(name='t')
    asyncio.run(h.on_tool_start(ctx, ag, t)); asyncio.run(h.on_tool_end(ctx, ag, t, TOOL_ERROR_PREFIX + '. Please try again.'))
    assert events[-1]['status'] == 'error'

# ---------------- Level 3a: scripted-model flows for the five prompts ----------------
def lead_flow(prompt, expect_tool, expect_agent_prefix):
    ev, r = run(prompt)
    lead_calls = [c for c in r.tool_calls if c['agent'] == 'Lead Agent']
    assert [c['name'] for c in lead_calls] == ['dispatch_research']
    assert any(c['name'] == expect_tool and c['agent'].startswith(expect_agent_prefix) for c in r.tool_calls), r.tool_calls
    first_lead = next(c for c in captured if 'dispatch_research' in [t['function']['name'] for t in c.get('tools') or []])
    assert first_lead.get('tool_choice') is None   # Gemini 400s on forced tool_choice + JSON output
    assert 'first action must be a dispatch_research call' in text_of(first_lead['messages'])   # routing note engaged
    return ev, r

def test_level3a_prompts():
    lead_flow('What are some announced スパリク events?', 'search_collabo_cafe', 'Activity')
    lead_flow('Compare historical weather in Tokyo in April and May.', 'analyze_historical_weather', 'Conditions')
    lead_flow('Find round-trip flights from JFK to Tokyo from May 14 to May 22, 2027.', 'search_flights', 'Booking')
    lead_flow('Find hotels in Ikebukuro from May 15 to May 22, 2027.', 'search_japan_hotels', 'Booking')
    ev, r = run('Summarize my current travel preferences.')
    assert r.tool_calls == [] and not any(e['type'] in ('tool_started', 'task_assigned') for e in ev)   # honest: no tools called
    assert all(c.get('tool_choice') is None for c in captured) and 'Routing check' not in text_of(captured[0]['messages']) and r.response == 'final synthesis'

def _skip(n, prompt='What are some announced スパリク events?'):
    global lead_skip_first, lead_calls_seen
    lead_skip_first, lead_calls_seen = n, 0
    try:
        sid = uuid.uuid4(); ev, r = run(prompt, sid)
        items = asyncio.run(app_module.SQLiteSession(str(sid), app_module.SESSIONS_DB).get_items())
        return ev, r, items
    finally: lead_skip_first = 0

def writer_requests(): return [c for c in captured if not c.get('tools')]

def test_gate_retries_then_succeeds():
    ev, r, items = _skip(1)
    assert any(e['type'] == 'research_retry' for e in ev) and not any(e['type'] == 'research_not_started' for e in ev)
    assert any(c['name'] == 'dispatch_research' for c in r.tool_calls) and r.response == 'final synthesis'
    assert 'previous attempt' in text_of([m for c in captured[1:2] for m in c['messages']]) or 'first action must be' in text_of([m for c in captured[1:2] for m in c['messages']])
    assert [i['role'] for i in items] == ['user', 'assistant']           # history holds Q/A text only, no tool traces

def test_gate_withholds_unresearched_answer():
    ev, r, items = _skip(2)
    assert any(e['type'] == 'research_retry' for e in ev) and any(e['type'] == 'research_not_started' for e in ev)
    assert 'final synthesis' not in r.response and r.blocks == [] and r.workspace_action == 'keep'
    assert not writer_requests()                                         # Writer never ran, so nothing could be invented

def test_writer_sees_only_findings():
    ev, r = run('What are some announced スパリク events?')
    w = writer_requests()
    assert len(w) == 1 and not w[0].get('tools')                         # exactly one Writer call, no tools
    wtext = text_of(w[0]['messages'])
    assert 'Researcher result 1 (activity, status: completed)' in wtext and 'findings: ' in wtext and 'スパリク' in wtext
    ev, r = run('Summarize my current travel preferences.')
    assert 'No research was run for this request' in text_of(writer_requests()[0]['messages'])   # no findings -> told so explicitly

def test_clarification_skips_writer():
    ev, r = run('CLARIFY find flights')
    assert r.response == 'Which dates would you like to travel?' and r.workspace_action == 'keep' and r.blocks == []
    assert not writer_requests() and not any(e['type'] == 'tool_started' for e in ev)

def test_history_is_labelled_unverified():
    sid = uuid.uuid4()
    run('Summarize my current travel preferences.', sid)
    run('Summarize my current travel preferences. again', sid)
    second_lead = next(c for c in captured if 'dispatch_research' in [t['function']['name'] for t in c.get('tools') or []])
    t = text_of(second_lead['messages'])
    assert 'Assistant (unverified): final synthesis' in t and 'are not evidence' in t

def test_context_timeline_records_every_agent():
    ev, r = run('What are some announced スパリク events?')
    events = app_module.context(r.run_id, 0)['events']
    agents = {e['agent'] for e in events}
    assert {'Lead Agent', 'Writer'} <= agents and any(a.startswith('Activity Agent') for a in agents)
    msgs = [e for e in events if e['type'] == 'message']
    assert any(e['agent'] == 'Lead Agent' and e['message']['role'] == 'system' and 'Lead Research Coordinator' in e['message']['content'] for e in msgs)
    assert any(e['agent'] == 'Writer' and e['message']['role'] == 'user' and 'Researcher result 1' in e['message']['content'] for e in msgs)
    assert any(e['message'].get('tool_calls') for e in msgs if e['agent'] == 'Lead Agent')          # dispatch_research call visible
    assert [e['seq'] for e in events] == list(range(len(events)))
    tail = app_module.context(r.run_id, len(events) - 2)['events']; assert [e['seq'] for e in tail] == [len(events) - 2, len(events) - 1]   # incremental
    assert any(x['type'] == 'context' for x in ev)                                                  # live 'context' events were emitted
    assert app_module.context('nope', 0) == {'events': []}

def test_gate_classifier_and_history():
    yes = ['What are some announced スパリク events?', 'Compare historical weather in Tokyo in April and May.', 'Find hotels in Ikebukuro from May 15 to May 22, 2027.',
           'Find round-trip flights from JFK to Tokyo from May 14 to May 22, 2027.', 'Is there a direct airport bus from Narita to Sunshine City?', 'Which public holidays fall in May 2027?']
    no = ['hi', 'Summarize my current travel preferences.', 'Thanks!', 'Update my must follow to arrive by May 16', 'I booked the hotel already.']
    assert all(needs_research(m) for m in yes) and not any(needs_research(m) for m in no)
    assert needs_research('Which of those hotels is cheaper?')       # old answers are not evidence: facts are researched again

# ---------------- weather forecast -> calendar, tool-call limits ----------------
from runtime.records import forecast_days
from runtime import research_state as rs

def test_forecast_days_only_from_real_forecasts():
    good = {'name': 'get_weather_forecast', 'result': json.dumps({'data_type': 'forecast', 'daily': [
        {'date': '2026-12-07', 'temperature_2m_max': 12.4, 'temperature_2m_min': 3.1, 'precipitation_probability_max': 30, 'weather_code': 61},
        {'date': '2026-12-08', 'temperature_2m_max': 9, 'temperature_2m_min': 1, 'precipitation_probability_max': 0, 'weather_code': 0}]})}
    err = {'name': 'get_weather_forecast', 'result': json.dumps({'error': 'window'})}
    hist = {'name': 'analyze_historical_weather', 'result': json.dumps({'data_type': 'historical_calendar_date_statistics_not_forecast', 'daily': [{'date': '2025-04-01', 'weather_code': 1}]})}
    days = forecast_days([good, err, hist, {'name': 'run_sql', 'result': '{}'}])
    assert [d['date'] for d in days] == ['2026-12-07', '2026-12-08']                    # historical stats and errors never reach the calendar
    assert days[0]['weather_code'] == 61 and days[0]['temp_max'] == 12.4 and days[0]['temp_min'] == 3.1 and days[0]['precip_probability'] == 30
    assert forecast_days([]) == []

def test_flow_adds_forecast_days_to_response():
    ev, r = run('What is the weather forecast in Tokyo for the next 3 days?')
    assert any(c['name'] == 'get_weather_forecast' and c['status'] != 'error' for c in r.tool_calls), r.tool_calls
    assert len(r.calendar_updates) == 3 and all(d.weather_code == 61 and d.temp_max == 10.0 and d.precip_probability == 20.0 for d in r.calendar_updates)
    ev, r = run('Compare historical weather in Tokyo in April and May.')
    assert r.calendar_updates == []                                                    # historical statistics are not calendar days

def test_tool_call_limits_per_answer():
    async def go():
        state = rs.ResearchState(trip=TravelContext())
        async def original(ctx, raw): return json.dumps({'status': 'ok'})
        mk = lambda name: SimpleNamespace(agent=SimpleNamespace(name=name))
        out = []
        for i in range(rs.MAX_TOOL_CALLS_PER_RESEARCHER + 1):
            out.append(json.loads(await state.invoke('run_sql', original, mk('A'), json.dumps({'q': i})))['status'])
        assert out[:rs.MAX_TOOL_CALLS_PER_RESEARCHER] == ['ok'] * rs.MAX_TOOL_CALLS_PER_RESEARCHER and out[-1] == 'budget_exceeded'   # one researcher capped
        assert json.loads(await state.invoke('run_sql', original, mk('B'), json.dumps({'q': 'b'})))['status'] == 'ok'             # others unaffected
        n = 0
        while json.loads(await state.invoke('run_sql', original, mk(f'C{n}'), json.dumps({'q': f'c{n}'})))['status'] == 'ok': n += 1
        assert state.tool_calls == rs.MAX_TOOL_CALLS and n > 0                                                                  # answer-wide cap
        assert 'Do not call more tools' in await state.invoke('run_sql', original, mk('D'), '{}')
    asyncio.run(go())
    assert rs.RESEARCHER_TURNS == 14                                                    # skincare-style turn limit for researchers

# ---------------- calendar changes, snapshot, extraction ----------------
from runtime.output_guard import validate_calendar_changes
from schemas import TravelOutput as TO

SNAP = [{'id': 'eabc', 'kind': 'event', 'title': 'Cafe A', 'start': '2027-01-10', 'end': '2027-01-12', 'origin': 'research'}]

def test_calendar_change_guard():
    mk = lambda *ch: TO.model_validate({'reply': 'r', 'calendar_changes': list(ch)})
    rm = {'action': 'remove', 'ids': ['eabc', 'ehallucinated', 'eabc']}
    assert validate_calendar_changes(mk(rm), SNAP, 'please delete the cafe').calendar_changes[0].ids == ['eabc']        # only real ids, once
    assert validate_calendar_changes(mk(rm), SNAP, 'what is on my calendar?').calendar_changes == []                    # never delete without being asked
    assert validate_calendar_changes(mk({'action': 'remove', 'ids': ['nope']}), SNAP, 'remove it').calendar_changes == []
    assert validate_calendar_changes(mk(rm), SNAP, '幫我把這個活動刪掉').calendar_changes != []                          # Chinese delete cue
    out = validate_calendar_changes(mk({'action': 'add', 'title': 'X', 'start_date': '2027-01-12', 'end_date': '2027-01-10'},
                                       {'action': 'add', 'title': '', 'start_date': '2027-01-12'}, {'action': 'add', 'title': 'Y', 'start_date': 'x'}), SNAP, 'add X')
    assert len(out.calendar_changes) == 1 and out.calendar_changes[0].end_date == '2027-01-12'                          # bad adds dropped; end fixed

def test_calendar_flow_snapshot_and_changes():
    ev, r = run('Summarize CAL-OPS the Cafe A event, please delete it', calendar=SNAP)
    w = writer_requests()[0]
    assert 'Current calendar items' in text_of(w['messages']) and 'eabc | event | Cafe A | 2027-01-10 to 2027-01-12 | research' in text_of(w['messages'])   # ids reach the Writer
    assert not any(c['name'] == 'dispatch_research' for c in r.tool_calls)                                             # a calendar edit is not a research request
    assert [(c.action, c.ids or c.title) for c in r.calendar_changes] == [('remove', ['eabc']), ('add', 'Dinner')]      # hallucinated id and bad date dropped
    ev, r = run('Summarize CAL-OPS what is on my calendar', calendar=SNAP)                                           # no delete request -> nothing removed, add still allowed
    assert [c.action for c in r.calendar_changes] == ['add']

def test_calendar_edit_requests_do_not_trigger_research():
    for m in ['Add dinner with Ken on Jan 12 to my calendar', 'Delete the Blue Lock event from the calendar', 'Remove the flight prices you found from the calendar', '幫我把京都刪除']:
        assert not needs_research(m), m
    assert needs_research('Find Blue Lock events in Tokyo')

def test_calendar_extraction_endpoint():
    from app import ExtractRequest, calendar_extract
    captured.clear()
    r = asyncio.run(calendar_extract(ExtractRequest(confirmed_bookings='JFK to HND May 14; hotel May 15-22', existing_plans='x', travel_window='May 2027')))
    assert [(i['title'], i['start_date'], i['end_date']) for i in r['items']] == [('Flight JFK to HND', '2027-05-14', '2027-05-14'), ('Hotel', '2027-05-15', '2027-05-22')]   # undated and backwards items dropped
    assert 'Travel window (user data): May 2027' in text_of(captured[0]['messages'])
    captured.clear()
    assert asyncio.run(calendar_extract(ExtractRequest()))['items'] == [] and not captured                              # nothing saved -> no LLM call
    r = asyncio.run(calendar_extract(ExtractRequest(confirmed_bookings='EXTRACT-FAIL')))
    assert r['items'] == [] and r['error']                                                                              # failure never invents items

def test_user_stated_plans_skip_lead_and_research():
    m = 'I plan to go to 中華街 and 山手西洋館 on Jan 11, and 伊勢山皇大神宮 and にじさんじ ぬいストア on Jan 12. could you help me add to my plan and calendar'
    ev, r = run(m)
    names = [e.get('type') for e in ev]
    assert 'routed_to_writer' in names and 'task_assigned' not in names                       # no research events
    assert not any(c['name'] == 'dispatch_research' for c in r.tool_calls)
    assert not any(t.get('tools') and 'dispatch_research' in [x['function']['name'] for x in t['tools']] for t in captured)   # Lead never called
    assert 'No research was run' in text_of(writer_requests()[0]['messages'])
    from runtime.followup import is_plan_entry
    for q in ['What are the opening hours of 山手西洋館?', 'Find Blue Lock events in Tokyo', 'Is 中華街 crowded on Jan 11?']:
        assert not is_plan_entry(q), q

def test_options_get_backend_costs_and_coverage_field():
    ev, r = run('Summarize OPT-OPS my options')
    assert len(r.options) == 1 and r.coverage == []
    cs = r.options[0]['cost_summary']
    assert cs['known_subtotals'] == {} and cs['estimated_total'] is None            # a "verified" price no tool returned is not counted
    assert 'Round trip' in cs['missing'] and 'Bus' in cs['missing']

def test_followup_about_earlier_prices_makes_zero_external_calls():
    ev = {'options': [{'title': 'Dec 16-22', 'departure_date': '2026-12-16', 'return_date': '2026-12-22', 'cost_summary': {'known_subtotals': {}, 'estimated_total': None, 'missing': ['Accommodation'],
          'reference': {'flights': {'reference_quotes': {'min': 280, 'max': 345, 'currency': 'USD', 'count': 5, 'mode': 'live', 'cache_hit': False, 'retrieved_at': '2026-12-06T10:00:00+00:00'}, 'return_selected': False}, 'hotels': []}}}]}
    ev_events, r = run('For the option A you gave me, are you able to get real-time price or the displayed price is just estimation?', evidence=ev)
    assert captured == [] and r.tool_calls == [] and r.blocks == [] and r.workspace_action == 'keep'          # no model call, no tool call, workspace untouched
    assert 'answered_from_evidence' in [e.get('type') for e in ev_events] and not any(e.get('type') == 'task_assigned' for e in ev_events)
    assert 'reference quotes' in r.response and '280' in r.response and 'live' in r.response and '2026-12-06T10:00:00' in r.response and 'not final' in r.response
    assert 'I did not run any search' in r.response and r.metrics['termination_reason'] == 'followup_from_existing_evidence'
    ev2, r2 = run('Where did the price for that option come from?')                                                # nothing stored: say so, still no research
    assert captured == [] and 'no earlier price results' in r2.response.lower() or 'do not have' in r2.response.lower()
    ev3, r3 = run('Please refresh the prices for option A', evidence=ev)                                           # an explicit refresh is a research request
    assert captured and any(c.get('tools') for c in captured) and 'answered_from_evidence' not in [e.get('type') for e in ev3]

def test_other_followups_use_stored_evidence_in_writer_without_research():
    ev = {'flights': [{'airline': 'Scoot', 'flight_numbers': ['TR874'], 'from': 'TPE', 'to': 'HND', 'departs': '2026-12-16 14:25', 'arrives': '2026-12-16 18:30', 'nonstop': True, 'price': 280, 'currency': 'USD', 'stage': 'outbound_options', 'mode': 'live', 'retrieved_at': 'T0'}]}
    _, r = run('Which flight did you recommend, why was it listed first, and is it nonstop?', evidence=ev)
    assert not any(c['name'] == 'dispatch_research' for c in r.tool_calls)

if __name__ == '__main__':
    for f in (test_level1_registration, test_level1_request_carries_tools, test_level2_event_flow_and_results, test_level2_parallel_interleaving,
              test_level2_errors_are_visible, test_level3a_prompts, test_gate_retries_then_succeeds, test_gate_withholds_unresearched_answer, test_writer_sees_only_findings, test_clarification_skips_writer, test_history_is_labelled_unverified, test_context_timeline_records_every_agent, test_gate_classifier_and_history, test_forecast_days_only_from_real_forecasts, test_flow_adds_forecast_days_to_response, test_tool_call_limits_per_answer, test_calendar_change_guard, test_calendar_flow_snapshot_and_changes, test_calendar_edit_requests_do_not_trigger_research, test_calendar_extraction_endpoint, test_user_stated_plans_skip_lead_and_research, test_options_get_backend_costs_and_coverage_field, test_followup_about_earlier_prices_makes_zero_external_calls, test_other_followups_use_stored_evidence_in_writer_without_research):
        f(); print('PASS', f.__name__)
