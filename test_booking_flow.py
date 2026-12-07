"""Offline tests: flight allocation, search coverage from tool calls, cost roll-up, flight/hotel tool fields."""
import asyncio, json, os
os.environ['FLIGHT_MODE'] = 'mock'; os.environ['HOTEL_MODE'] = 'mock'
from datetime import date, timedelta
from runtime.research_state import ResearchState
from runtime.search_coverage import build_coverage
from runtime.trip_costs import compute_costs
from schemas import TravelOption, CostComponent
from travel_context import TravelContext
from tools import flights, hotels

D = lambda n: str(date.today() + timedelta(days=n))

def call(name, args, result, status='returned', agent='Booking Agent'):
    return {'id': 'x', 'name': name, 'args': args, 'result': json.dumps(result), 'status': status, 'agent': agent}

def test_flight_tool_fields():
    r = flights._flights('JFK', 'HND', D(60), D(70))
    assert r['price_basis'].startswith('round_trip_quote') and r['travelers'] == {'adults': 1, 'children': 0} and r['retrieved_at']
    o = r['options'][0]
    assert o['arrives_local'] if 'arrives_local' in o else o['arrives_local'.replace('arrives', 'arrives')]
    assert o['arrival_date_offset_days'] == 1                       # mock overnight flight lands next day
    c = flights._calendar('JFK', 'HND', D(60), D(66), 7)
    assert c['price_basis'] == 'round_trip_for_this_date_pair' and all('return_date' in p for p in c['prices'])

def test_hotel_tool_fields():
    r = json.loads(hotels._search('横浜', D(30), D(32)))
    assert r['searched_nights'] == 2 and 'not confirmed' in r['multi_night_note'] and r['retrieved_at_utc']

def test_flight_allocation_reserves_returns():
    st = ResearchState(trip=TravelContext())
    A = {'outbound_date': D(60), 'return_date': D(67)}; B = {'outbound_date': D(61), 'return_date': D(68)}; C = {'outbound_date': D(62), 'return_date': D(69)}
    assert st.flight_allocation(A) is None; st.paid_counts['search_flights'] = 1     # outbound A
    assert 'calendar' in st.flight_allocation(B)                                      # second pair needs calendar shortlist first
    st.paid_counts['search_flight_calendar'] = 1
    assert st.flight_allocation(B) is None; st.paid_counts['search_flights'] = 2     # outbound B (2 returns now owed, 2 calls left)
    blocked = st.flight_allocation(C)
    assert blocked and 'return' in blocked                                           # a third outbound would starve the return legs
    assert st.flight_allocation({**A, 'departure_token': 't'}) is None               # return leg for A always allowed
    assert st.flight_allocation({'outbound_date': D(60)}) is None                    # one-way never blocked

def test_invoke_enforces_allocation_and_budget():
    st = ResearchState(trip=TravelContext()); st.paid_counts['search_flight_calendar'] = 1
    async def original(ctx, raw): return json.dumps({'status': 'ok'})
    class Ctx: agent = type('A', (), {'name': 'Booking Agent'})()
    async def go():
        outs = []
        for n in range(4):
            outs.append(json.loads(await st.invoke('search_flights', original, Ctx, json.dumps({'outbound_date': D(60 + n), 'return_date': D(67 + n)}))))
        return outs
    outs = asyncio.run(go())
    assert [o.get('status') for o in outs] == ['ok', 'ok', 'budget_exceeded', 'budget_exceeded'] and outs[2]['reason'] == 'reserved_for_return_legs'

def test_coverage_from_tool_calls():
    cal = call('search_flight_calendar', {'departure_id': 'JFK', 'arrival_id': 'HND', 'start_date': D(60), 'end_date': D(62), 'round_trip_days': 7},
               {'mode': 'live', 'currency': 'USD', 'retrieved_at': 't', 'prices': [{'outbound_date': D(60), 'return_date': D(67), 'price': 900}]})
    empty = call('search_flight_calendar', {'departure_id': 'JFK', 'arrival_id': 'HND', 'start_date': D(70), 'end_date': D(72)}, {'mode': 'live', 'currency': 'USD', 'prices': []})
    err = call('search_flights', {'departure_id': 'JFK', 'arrival_id': 'HND', 'outbound_date': D(60), 'return_date': D(67)}, {'error': 'Local daily flight request budget exhausted.'})
    bud = call('search_flights', {'departure_id': 'JFK', 'arrival_id': 'HND', 'outbound_date': D(61), 'return_date': D(68)}, {'status': 'budget_exceeded', 'message': 'reserved'}, status='budget_exceeded')
    htl = call('search_japan_hotels', {'keyword': '横浜', 'check_in': D(80), 'check_out': D(82)}, {'status': 'mock', 'hotels': []})
    cov = build_coverage([cal, empty, err, bud, htl, call('run_sql', {}, {})])
    assert [e['status'] for e in cov] == ['ok', 'no_results', 'error', 'budget_exceeded', 'no_results']       # one entry per flight/hotel call only
    assert cov[0]['combos'] == [{'outbound': D(60), 'return': D(67), 'price': 900, 'currency': 'USD'}]       # pair stays together
    assert cov[0]['mode'] == 'live' and cov[4]['mode'] == 'mock' and cov[4]['nights'] == 2 and not cov[4]['priced']
    assert 'budget' in cov[2]['limitations'] and cov[2]['status'] != 'ok'

def test_cost_rules():
    calls = [call('search_flights', {}, {'currency': 'USD', 'options': [{'price': 1200}]}), call('search_japan_hotels', {}, {'hotels': [{'lowestPriceYen': 25430}]})]
    o = TravelOption(title='A', costs=[
        CostComponent(label='Round trip', category='flight', basis='round_trip', unit_amount=1200, currency='USD', status='verified'),
        CostComponent(label='Outbound again', category='flight', basis='one_way_outbound', unit_amount=600, currency='USD', status='verified'),
        CostComponent(label='Hotel', category='accommodation', basis='per_night', unit_amount=25430, quantity=2, currency='JPY', status='verified'),
        CostComponent(label='Invented', category='flight', basis='one_way_return', unit_amount=1, currency='USD', status='verified'),
        CostComponent(label='Bus', category='airport_transfer', basis='fixed', currency='JPY', status='missing')])
    r = compute_costs(o, calls)
    assert r['known_subtotals'] == {'USD': 1200.0, 'JPY': 50860.0}                    # no double count; per-currency; nights x nightly
    assert r['estimated_total'] is None and not r['complete'] and 'Bus' in r['missing']
    assert any('double counting' in n for n in r['notes']) and any('different currencies' in n for n in r['notes'])
    hotel = [c for c in r['components'] if c['label'] == 'Hotel'][0]
    assert hotel['status'] == 'estimated'
    o2 = TravelOption(title='B', costs=[CostComponent(label='Round trip', category='flight', basis='round_trip', unit_amount=1200, currency='USD', status='verified'),
                                        CostComponent(label='Fake', category='accommodation', basis='stay_total', unit_amount=777, currency='USD', status='verified')])
    r2 = compute_costs(o2, calls)
    assert r2['known_subtotals'] == {'USD': 1200.0} and 'Fake' in r2['missing']        # price not found in any tool result is not counted
    o3 = TravelOption(title='C', costs=[CostComponent(label='Round trip', category='flight', basis='round_trip', unit_amount=1200, currency='USD', status='verified')])
    assert compute_costs(o3, calls)['estimated_total'] == {'amount': 1200.0, 'currency': 'USD', 'estimated': False}

if __name__ == '__main__':
    for f in (test_flight_tool_fields, test_hotel_tool_fields, test_flight_allocation_reserves_returns, test_invoke_enforces_allocation_and_budget, test_coverage_from_tool_calls, test_cost_rules):
        f(); print('PASS', f.__name__)
