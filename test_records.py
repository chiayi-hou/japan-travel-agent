"""Offline tests: hotel identity matching, structured records, partial prices, candidate plans. No network or paid calls."""
import json, os
os.environ['FLIGHT_MODE'] = 'mock'; os.environ['HOTEL_MODE'] = 'mock'
from datetime import date, timedelta
from tools import hotels
from runtime.records import build_records, reference_for_option, option_geometry, hotel_records
from runtime.search_coverage import build_coverage
from runtime.trip_costs import compute_costs
from runtime.planner import candidate_pairs
from runtime.findings import digest
from schemas import TravelOption, CostComponent, WorkspaceBlock
import app

D = lambda n: str(date.today() + timedelta(days=n))
def call(name, args, result, status='returned'): return {'id': 'x', 'name': name, 'args': args, 'result': json.dumps(result), 'status': status, 'agent': 'Booking Agent · 1'}

AKITA = {'name': 'ホテルメトロポリタン秋田', 'area': '秋田県 > 秋田市', 'address': '秋田県秋田市中通7-1-2', 'rating': 4.2, 'reviewCount': 800, 'lowestPriceYen': 13000, 'priceFromYen': 13000, 'priceToYen': 13000, 'hotelUrl': 'https://www.jalan.net/akita/'}
IKE = {'name': 'ホテルメトロポリタン', 'area': '東京 > 池袋・目白・板橋・赤羽', 'address': '東京都豊島区西池袋１−６−１', 'rating': 4.0, 'reviewCount': 5000, 'lowestPriceYen': 26000, 'priceFromYen': 26000, 'priceToYen': 26000, 'hotelUrl': 'https://www.jalan.net/ike/'}
BASE = {'source': 'Jalan via Apify', 'requested_stay': {'keyword': 'ホテルメトロポリタン池袋', 'checkInDate': D(30), 'nights': 2, 'adults': 1, 'rooms': 1}, 'requested_checkout': D(32), 'currency': 'JPY'}

def result(rows, kw='ホテルメトロポリタン池袋', specific=True): return hotels._screened_result(BASE, kw, rows, specific, 3, {'retrieved_at_utc': 't', 'api_called': True})

def test_akita_is_rejected_for_ikebukuro_search():
    r = result([AKITA])
    assert r['api_status'] == 'ok' and r['status'] == 'no_matching_hotel' and r['hotels'] == []                  # API success is not a property match
    assert r['rejected_candidates'][0]['name'] == 'ホテルメトロポリタン秋田' and 'lowestPriceYen' not in r['rejected_candidates'][0] and '13000' not in json.dumps(r['rejected_candidates'])
    r = result([AKITA, IKE])
    assert [h['name'] for h in r['hotels']] == ['ホテルメトロポリタン'] and r['hotels'][0]['match_status'] == 'matched' and r['status'] == 'ok'
    amb = result([AKITA, IKE], kw='ホテルメトロポリタン')                                                          # bare chain name, two places: do not guess
    assert amb['status'] == 'ambiguous_hotel' and amb['hotels'] == [] and 'lowestPriceYen' not in json.dumps(amb['ambiguous_candidates'])
    area = result([IKE, AKITA], kw='池袋', specific=False)
    assert [h['match_status'] for h in area['hotels']] == ['area_match', 'nearby_alternative']                       # nearby alternatives are labelled

def test_rejected_hotel_never_reaches_records_digest_costs_or_coverage():
    bad = call('search_japan_hotels', {'keyword': 'ホテルメトロポリタン池袋', 'check_in': D(30), 'check_out': D(32)}, result([AKITA]))
    assert hotel_records([bad]) == [] and build_records([bad])['hotels'] == []
    d = digest([bad])[0]
    assert 'NO_MATCHING_HOTEL' in d and 'NO price may be used' in d and '13000' not in d
    cov = build_coverage([bad])[0]
    assert cov['status'] == 'no_match' and not cov['priced'] and cov['rejected_count'] == 1
    o = TravelOption(title='A', costs=[CostComponent(label='Hotel', category='accommodation', basis='stay_total', unit_amount=13000, currency='JPY', status='verified')])
    c = compute_costs(o, [bad], build_records([bad]))
    assert c['known_subtotals'] == {} and 'Hotel' in c['missing']                                                    # the Akita price is not counted
    good = call('search_japan_hotels', {'keyword': 'ホテルメトロポリタン池袋', 'check_in': D(30), 'check_out': D(32)}, result([AKITA, IKE]))
    rec = build_records([good])['hotels']
    assert len(rec) == 1 and rec[0]['name'] == 'ホテルメトロポリタン' and rec[0]['url'] == 'https://www.jalan.net/ike/' and rec[0]['price'] == 26000 and 'per night' in rec[0]['price_note']
    assert compute_costs(o.model_copy(update={'costs': [CostComponent(label='Hotel', category='accommodation', basis='stay_total', unit_amount=26000, currency='JPY', status='verified')]}), [good], build_records([good]))['known_subtotals'] == {'JPY': 26000.0}

def five_flight_call():
    seg = lambda al, fn, d, a: {'airline': al, 'flight_number': fn, 'departure_airport': {'id': 'TPE', 'time': f'2026-12-16 {d}'}, 'arrival_airport': {'id': 'HND', 'time': f'2026-12-16 {a}'}, 'extensions': ['Carry-on bag included']}
    rows = [('Scoot', 'TR874', '14:25', '18:30', 280), ('Peach', 'MM628', '17:15', '21:30', 298), ('Jetstar', 'GK14', '12:50', '16:55', 304), ('Scoot', 'TR866', '06:50', '10:55', 322), ('Tigerair', 'IT200', '06:10', '10:35', 345)]
    opts = [{'price': p, 'total_duration': 245, 'segments': [seg(al, fn, d, a)], 'nonstop': True, 'stops': 0, 'departs_local': f'2026-12-16 {d}', 'arrives_local': f'2026-12-16 {a}', 'arrival_date_offset_days': 0, 'departure_token': '***'} for al, fn, d, a, p in rows]
    return call('search_flights', {'departure_id': 'TPE', 'arrival_id': 'HND', 'outbound_date': '2026-12-16', 'return_date': '2026-12-22'},
                {'mode': 'live', 'retrieved_at': '2026-12-06T10:00:00+00:00', 'currency': 'USD', 'travelers': {'adults': 1, 'children': 0}, 'stage': 'outbound_options',
                 'price_basis': 'round_trip_quote_for_outbound_selection_not_final', 'requested': {'outbound_date': '2026-12-16', 'return_date': '2026-12-22'}, 'options': opts})

def test_all_five_flights_become_structured_records_without_tokens():
    recs = build_records([five_flight_call()])['flights']
    assert [(r['airline'], r['flight_numbers'][0], r['price']) for r in recs] == [('Scoot', 'TR874', 280), ('Peach', 'MM628', 298), ('Jetstar', 'GK14', 304), ('Scoot', 'TR866', 322), ('Tigerair', 'IT200', 345)]
    r = recs[0]
    assert (r['from'], r['to'], r['departs'], r['arrives'], r['duration_min'], r['nonstop'], r['currency'], r['mode'], r['retrieved_at']) == ('TPE', 'HND', '2026-12-16 14:25', '2026-12-16 18:30', 245, True, 'USD', 'live', '2026-12-06T10:00:00+00:00')
    assert r['price_basis'].startswith('round_trip_quote') and r['outbound_date'] == '2026-12-16' and r['return_date'] == '2026-12-22' and r['travelers'] == {'adults': 1, 'children': 0} and r['baggage'] == ['Carry-on bag included']
    assert 'departure_token' not in json.dumps(recs) and len({x['key'] for x in recs}) == 5

def test_one_plan_shows_partial_prices_and_several_choices():
    calls = [five_flight_call()]; records = build_records(calls)
    opt = TravelOption(title='Dec 16-22', departure_date='2026-12-16', return_date='2026-12-22', stays=[{'city': 'Yokohama', 'check_in': '2026-12-17', 'check_out': '2026-12-19'}, {'city': 'Ikebukuro', 'check_in': '2026-12-19', 'check_out': '2026-12-21'}])
    b = app.build_option(opt, calls, records, {})
    ref = b['cost_summary']['reference']
    q = ref['flights']['reference_quotes']
    assert (q['min'], q['max'], q['currency'], q['count'], q['nonstop_count'], q['mode']) == (280, 345, 'USD', 5, 5, 'live') and 'not finalized' in q['basis'] and ref['flights']['return_selected'] is False
    assert len(ref['flights']['choices']) == 5 and [h['priced'] for h in ref['hotels']] == [False, False]
    assert b['cost_summary']['estimated_total'] is None and not b['cost_summary']['complete'] and b['cost_summary']['known_subtotals'] == {}   # total incomplete, yet reference prices are present
    g = b['geometry']; assert g['trip_nights'] == 6 and g['stay_nights'] == [2, 2] and g['uncovered_nights'] == 2 and b['trip_nights'] == 6
    old = {'flights': [dict(records['flights'][0], key='older', retrieved_at='2026-12-01T00:00:00+00:00')], 'hotels': []}
    assert app.build_option(opt, [], {'flights': [], 'hotels': []}, old)['cost_summary']['reference']['flights']['reference_quotes']['count'] == 1   # earlier results still feed the plan

def test_candidate_pairs_give_distinct_alternatives_or_one():
    cal = {'kind': 'flight_calendar', 'status': 'ok', 'route': 'TPE→HND', 'mode': 'live', 'combos': [
        {'outbound': D(60), 'return': D(66), 'price': 300, 'currency': 'USD'}, {'outbound': D(61), 'return': D(67), 'price': 305, 'currency': 'USD'},
        {'outbound': D(65), 'return': D(71), 'price': 340, 'currency': 'USD'}, {'outbound': D(59), 'return': D(65), 'price': 420, 'currency': 'USD'}]}
    pairs = candidate_pairs([cal])
    assert 2 <= len(pairs) <= 3 and len({(p['outbound'], p['return']) for p in pairs}) == len(pairs) and pairs[0]['price'] == 300 and pairs[0]['nights'] == 6
    assert any(p['outbound'] == D(59) for p in pairs)                                                                   # earliest departure offered as a real alternative
    one = candidate_pairs([{**cal, 'combos': cal['combos'][:1]}])
    assert len(one) == 1                                                                                                # no fabricated alternatives

def test_block_metadata_not_titles_decides_the_section():
    b = WorkspaceBlock.model_validate({'kind': 'table', 'title': 'Anything', 'section': 'historical', 'subsection': 'occupancy'})
    assert (b.section, b.subsection) == ('historical', 'occupancy') and WorkspaceBlock(kind='table', title='x').section == 'live_research'

if __name__ == '__main__':
    for f in [v for k, v in sorted(globals().items()) if k.startswith('test_')]:
        f(); print('PASS', f.__name__)
