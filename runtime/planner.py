"""Candidate date pairs computed in code from real flight-calendar quotes (the Writer then explains them)."""
from datetime import datetime


def _d(x):
    try: return datetime.fromisoformat(x).date()
    except (TypeError, ValueError): return None


def candidate_pairs(coverage, limit=3):
    """Up to `limit` meaningfully different (departure, return) pairs: cheapest, a clearly different alternative, and earliest."""
    rows = []
    for e in coverage or []:
        if e.get('kind') == 'flight_calendar' and e.get('status') == 'ok':
            for c in e.get('combos') or []:
                a, b = _d(c.get('outbound')), _d(c.get('return'))
                if a and b and b > a:
                    rows.append({**c, 'nights': (b - a).days, 'route': e.get('route'), 'mode': e.get('mode')})
    if not rows:
        return []
    picks = []
    def add(r, why):
        if r and all((r['outbound'], r['return']) != (p['outbound'], p['return']) for p in picks):
            picks.append({**r, 'why': why})
    cheapest = min(rows, key=lambda r: (r['price'], r['outbound']))
    add(cheapest, 'lowest quoted price')
    def different(r):
        return abs((_d(r['outbound']) - _d(cheapest['outbound'])).days) >= 2 or r['nights'] != cheapest['nights']
    alt = [r for r in rows if different(r) and r['currency'] == cheapest['currency']]
    if alt: add(min(alt, key=lambda r: (r['price'], r['outbound'])), 'cheapest clearly different date/length')
    add(min(rows, key=lambda r: (r['outbound'], r['price'])), 'earliest departure in the searched window')
    return picks[:limit]


def candidates_text(pairs):
    if not pairs:
        return ''
    return 'Candidate date pairs computed by code from the flight calendar (round-trip quotes per pair; explain trade-offs, do not invent others):\n' + '\n'.join(
        f"- {p['outbound']} -> {p['return']} ({p['nights']} nights): {p['price']} {p['currency']} [{p['why']}; {p.get('mode')}]" for p in pairs)
