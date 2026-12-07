"""Search coverage built from actual runtime tool calls (never from what the Lead remembers).

One entry per flight or hotel tool call. A calendar entry carries its date combinations; each combination keeps its
outbound and return date together because a round-trip quote belongs to that pair, not to either date alone.
A searched date is not a verified price: `priced` is true only when the tool returned a numeric price.
"""
import json
from datetime import datetime, timezone

FLIGHT_TOOLS = {'search_flight_calendar': 'flight_calendar', 'search_flights': 'flight_detail', 'search_japan_hotels': 'hotel'}


def _load(call):
    try:
        data = json.loads(call.get('result') or '{}')
    except (ValueError, TypeError):
        return None
    return data if isinstance(data, dict) else None


def _status(call, data, priced):
    s = call.get('status')
    if s == 'budget_exceeded' or (data or {}).get('status') == 'budget_exceeded':
        return 'budget_exceeded'
    if data and data.get('status') in ('no_matching_hotel', 'ambiguous_hotel'):
        return 'no_match' if data['status'] == 'no_matching_hotel' else 'ambiguous'
    if data is None or (data.get('error') or s == 'error' or data.get('status') == 'error'):
        return 'error'
    return 'ok' if priced else 'no_results'


def _mode(data):
    if not data:
        return ''
    if data.get('mode') in ('mock', 'live'):
        return data['mode']
    return 'mock' if data.get('status') == 'mock' else ('live' if data.get('api_called') or data.get('source') else '')


def _limit(call, data):
    if data and data.get('error'):
        return str(data['error'])[:200]
    if data and data.get('message') and _status(call, data, False) in ('error', 'budget_exceeded'):
        return str(data['message'])[:200]
    return ''


def build_coverage(tool_calls):
    out = []
    for n, call in enumerate(tool_calls or []):
        kind = FLIGHT_TOOLS.get(call.get('name'))
        if not kind:
            continue
        args, data = call.get('args') or {}, _load(call)
        e = {'id': f'{kind}-{n}', 'kind': kind, 'mode': _mode(data), 'retrieved_at': (data or {}).get('retrieved_at') or (data or {}).get('retrieved_at_utc') or '',
             'agent': call.get('agent', ''), 'currency': (data or {}).get('currency', ''), 'limitations': ''}
        if kind == 'flight_calendar':
            rows = [r for r in (data or {}).get('prices', []) if isinstance(r.get('price'), (int, float))]
            one_way = bool(args.get('one_way'))
            e.update(route=f"{args.get('departure_id', '')}→{args.get('arrival_id', '')}", search_type='one_way_calendar' if one_way else 'round_trip_calendar',
                     range_start=args.get('start_date', ''), range_end=args.get('end_date', ''), round_trip_days=None if one_way or args.get('fixed_outbound') else args.get('round_trip_days', 7),
                     fixed_outbound=bool(args.get('fixed_outbound')), travelers=(data or {}).get('travelers'),
                     combos=[{'outbound': r.get('outbound_date', ''), 'return': r.get('return_date', ''), 'price': r['price'], 'currency': e['currency']} for r in rows],
                     priced=bool(rows))
            e['limitations'] = 'Calendar quotes are estimates for the date pair; no arrival date, itinerary or availability.'
        elif kind == 'flight_detail':
            opts = [o for o in (data or {}).get('options', []) if isinstance(o.get('price'), (int, float))]
            stage = (data or {}).get('stage', 'return_options' if args.get('departure_token') else 'outbound_options' if args.get('return_date') else 'one_way')
            e.update(route=f"{args.get('departure_id', '')}→{args.get('arrival_id', '')}", search_type=f'detail_{stage}', outbound=args.get('outbound_date', ''), **{'return': args.get('return_date') or ''},
                     option_count=len((data or {}).get('options', [])), lowest_price=min((o['price'] for o in opts), default=None), priced=bool(opts),
                     price_basis=(data or {}).get('price_basis', ''))
            e['limitations'] = 'Outbound quote of a round trip is not the final fare; the return step gives the selected pair.' if stage == 'outbound_options' else ''
        else:
            hotels = (data or {}).get('hotels') or []
            priced_h = [h for h in hotels if isinstance(h.get('lowestPriceYen'), (int, float)) or isinstance(h.get('priceFromYen'), (int, float))]
            e.update(search_type='hotel_stay', keyword=args.get('keyword', ''), check_in=args.get('check_in', ''), check_out=args.get('check_out', ''),
                     hotel_count=len(hotels), priced=bool(priced_h), currency='JPY')
            try:
                e['nights'] = (datetime.fromisoformat(e['check_out']) - datetime.fromisoformat(e['check_in'])).days
            except ValueError:
                e['nights'] = None
            e['limitations'] = 'Price basis (night/person/room/stay) and nightly availability are not confirmed by the source.'
            e['rejected_count'] = len((data or {}).get('rejected_candidates') or [])
            if data and data.get('status') in ('no_matching_hotel', 'ambiguous_hotel'):
                e['limitations'] = (data.get('message') or '')[:200]
        e['status'] = _status(call, data, e['priced'])
        if e['mode'] == 'mock' and e['status'] == 'ok':
            e['limitations'] = ('Synthetic mock data, not a real price. ' + e['limitations']).strip()
        lim = _limit(call, data)
        if lim:
            e['limitations'] = lim
        out.append(e)
    return out
