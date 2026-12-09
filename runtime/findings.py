"""Compact research findings.

Researchers end their report with two machine-readable lines (UNRESOLVED / FURTHER_RESEARCH). Everything else is
derived from the real tool calls (statuses, budget blocks, errors) and from a compact evidence digest of flight and
hotel results, so the Lead and Writer see exact prices/dates without receiving raw API responses. Raw results stay
in the Activity Panel (hooks.tool_calls)."""
import json
import re
from runtime.records import extract_event_records

TRAILER_UNRESOLVED = re.compile(r'^\s*UNRESOLVED\s*:\s*(.*)$', re.I | re.M)
TRAILER_FURTHER = re.compile(r'^\s*FURTHER_RESEARCH\s*:\s*(useful|not_useful|blocked)\b', re.I | re.M)
REPORT_LIMIT = {'activity': 7000}
DEFAULT_REPORT_LIMIT = 3500
LEAD_REPORT_LIMIT = 1200


def split_trailer(text):
    text = str(text or '')
    un = TRAILER_UNRESOLVED.findall(text)
    fu = TRAILER_FURTHER.findall(text)
    body = TRAILER_FURTHER.sub('', TRAILER_UNRESOLVED.sub('', text)).strip()
    unresolved = (un[-1].strip() if un else '')
    if unresolved.lower() in ('none', 'n/a', '-', 'nothing'):
        unresolved = ''
    return body, unresolved, (fu[-1].lower() if fu else 'unknown')


def _load(call):
    try:
        d = json.loads(call.get('result') or '{}')
    except (ValueError, TypeError):
        return None
    return d if isinstance(d, dict) else None


def _clock(v):
    return (v or '')[-5:] if v else ''


def digest(calls):
    """Exact, compact records from flight and hotel tool results (not the raw payloads)."""
    out = []
    for c in calls:
        d, name = _load(c), c.get('name')
        if d and d.get('status') in ('no_matching_hotel', 'ambiguous_hotel'):
            st = d.get('requested_stay') or {}
            out.append(f"Hotels '{st.get('keyword')}' {st.get('checkInDate')} {st.get('nights')}n: {d['status'].upper()} - the property was not found (rejected: {', '.join(str(x.get('name')) for x in d.get('rejected_candidates') or []) or 'none'}); NO price may be used.")
            continue
        if not d or d.get('error') or d.get('status') in ('error', 'budget_exceeded'):
            continue
        mode = d.get('mode') or ('mock' if d.get('status') == 'mock' else 'live')
        stamp = d.get('retrieved_at') or d.get('retrieved_at_utc') or ''
        cur = d.get('currency', '')
        if name == 'compare_monthly_accommodation':
            out.append('Verified historical SQL aggregates: ' + json.dumps({k:d.get(k) for k in ('scope','price_index_sql_result','room_occupancy_sql_result','source')},ensure_ascii=False))
        elif name == 'run_sql':
            out.append('SQL result: ' + json.dumps({'query':(c.get('args') or {}).get('query'),'columns':d.get('columns'),'rows':d.get('rows'),'truncated':d.get('truncated')},ensure_ascii=False)[:2500])
        elif name == 'search_flight_calendar':
            rows = sorted(d.get('prices') or [], key=lambda r: r['price'])[:6]
            q = d.get('query') or {}
            out.append(f"Flight calendar {q.get('departure_id','')}->{q.get('arrival_id','')} {q.get('date_range_start','')}..{q.get('date_range_end','')} [{mode}, {cur}, {d.get('price_basis','')}, travelers {d.get('travelers')}, {stamp}]: {len(d.get('prices') or [])} pairs priced; cheapest "
                       + '; '.join(f"{r['outbound_date']}->{r.get('return_date','one-way')} {r['price']}" for r in rows) + f". {d.get('nonstop_filter','')}")
        elif name == 'search_flights':
            req = d.get('requested') or {}
            head = f"Flights [{d.get('stage')}, {mode}, {cur}, {d.get('price_basis','')}, travelers {d.get('travelers')}, {stamp}] out {req.get('outbound_date')} ret {req.get('return_date')}; nonstop {d.get('nonstop_count')}, connecting {d.get('connecting_count')}"
            lines = []
            for o in (d.get('options') or []):
                segs = o.get('segments') or []
                al = ','.join(sorted({s.get('airline', '') for s in segs if s.get('airline')}))
                lines.append(f"{'NONSTOP' if o.get('nonstop') else str(o.get('stops'))+' stop(s)'} {al} {(o.get('segments') or [{}])[0].get('departure_airport',{}).get('id','')}->{o.get('arrival_airport_code','')} dep {o.get('departs_local')} arr {o.get('arrives_local')} (+{o.get('arrival_date_offset_days','?')}d) price {o.get('price')}" + (' [has departure_token]' if o.get('departure_token') else ''))
            out.append(head + ':\n  ' + '\n  '.join(lines))
        elif name == 'search_japan_hotels':
            st = d.get('requested_stay') or {}
            hs = [f"{h.get('name')} ({h.get('area')}) from {h.get('lowestPriceYen')} JPY, rating {h.get('rating')}, {h.get('address')}, {h.get('hotelUrl')}" for h in (d.get('hotels') or [])]
            out.append(f"Hotels '{st.get('keyword')}' {st.get('checkInDate')} {st.get('nights')}n, adults {st.get('adults')}, rooms {st.get('rooms')} [{d.get('status')}, JPY, {stamp}] price basis unknown (night/person/room/stay not stated): " + ('; '.join(hs) or 'no results (not proof of no availability)'))
    return out


def tool_summary(calls):
    counts, blocked, errors = {}, [], []
    for c in calls:
        key = f"{c.get('name')}:{c.get('status')}"
        counts[key] = counts.get(key, 0) + 1
        d = _load(c) or {}
        if c.get('status') == 'budget_exceeded' or d.get('status') == 'budget_exceeded':
            blocked.append({'tool': c.get('name'), 'reason': d.get('reason', 'budget')})
        elif c.get('status') == 'error' or d.get('error'):
            errors.append({'tool': c.get('name'), 'error': str(d.get('error') or d.get('message') or c.get('result'))[:160]})
    return counts, blocked, errors


def compact(agent, specialty, keyword, task, status, text, calls):
    body, unresolved, further = split_trailer(text)
    events = []
    if specialty == 'activity' and status == 'completed':
        diagnostics = []
        body, events = extract_event_records(body, calls, diagnostics)
        if diagnostics:
            body = 'Event validation: ' + ' | '.join(diagnostics[:8]) + '\n' + body
        if events:
            body += '\nValidated event records: ' + '; '.join(f"{e['title']} ({e['venue']}, {e['start_date'] or 'date unverified'} to {e['end_date'] or 'date unverified'})" for e in events)
        else:
            body += '\nNo structured event record passed source/venue validation. Do not claim a calendar update.'
    counts, blocked, errors = tool_summary(calls)
    if blocked and further == 'unknown':
        further = 'blocked'
    limit = REPORT_LIMIT.get(specialty, DEFAULT_REPORT_LIMIT)
    return {'agent': agent, 'specialty': specialty, 'keyword': keyword, 'status': status, 'task': task[:600],
            'findings': body[:limit], 'evidence': digest(calls), 'unresolved': unresolved, 'further_research': further,
            'blocked_tools': blocked, 'tool_errors': errors, 'tool_summary': counts, 'events': events, 'event_protocol': specialty == 'activity' and bool(re.search(r'^\s*EVENT_RECORDS:', str(text or ''), re.M))}


def for_lead(f):
    """What the Lead sees after a batch: decision-relevant, not the whole report."""
    return {k: (f[k][:LEAD_REPORT_LIMIT] if k == 'findings' else f[k]) for k in
            ('agent', 'specialty', 'status', 'findings', 'evidence', 'unresolved', 'further_research', 'blocked_tools', 'tool_errors') if k in f}
