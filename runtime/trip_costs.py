"""Deterministic cost roll-up for proposed travel options.

The model proposes components (what each cost is, its unit price and quantity); this module does the arithmetic,
so totals are never model-written. Rules:
- A component marked verified must match a price that really appeared in a flight/hotel tool result; otherwise it is
  demoted to unverified and left out of the known subtotal.
- A round-trip fare is counted once. If a round-trip fare is present, one-way leg components are dropped as double counting.
- Currencies are never mixed: subtotals are per currency, and an overall total exists only for a single currency
  with no missing or unverified component.
"""
import json
import re


def tool_prices(tool_calls, records=None):
    """Numeric prices actually returned by flight and hotel tools, keyed by currency."""
    found = {}
    def add(cur, v):
        if isinstance(v, (int, float)):
            found.setdefault((cur or '').upper(), set()).add(float(v))
    for r in (records or {}).get('flights', []) + (records or {}).get('hotels', []):
        add(r.get('currency'), r.get('price'))
    for c in tool_calls or []:
        try:
            d = json.loads(c.get('result') or '{}')
        except (ValueError, TypeError):
            continue
        if not isinstance(d, dict):
            continue
        cur = d.get('currency', '')
        for r in d.get('prices', []) or []:
            add(cur, r.get('price')); add(cur, r.get('low_price'))
        for o in d.get('options', []) or []:
            add(cur, o.get('price'))
        for h in d.get('hotels', []) or []:
            for k in ('lowestPriceYen', 'priceFromYen', 'priceToYen'):
                add('JPY', h.get(k))
    return found


def _unit_ok(prices, cur, unit):
    return unit is not None and (float(unit) in prices.get(cur, set()))


def compute_costs(option, tool_calls, records=None):
    """option: TravelOption (pydantic). Returns a dict that replaces option.cost_summary."""
    prices = tool_prices(tool_calls, records)
    comps, notes = [], []
    has_rt = any(c.category == 'flight' and c.basis == 'round_trip' for c in option.costs)
    for c in option.costs:
        cur = (c.currency or '').upper()
        qty = c.quantity if c.quantity and c.quantity > 0 else 1
        status = c.status
        if has_rt and c.category == 'flight' and c.basis in ('one_way_outbound', 'one_way_return'):
            notes.append(f'"{c.label}" ignored: the round-trip fare already covers both flights (no double counting).')
            continue
        amount = None if c.unit_amount is None else round(c.unit_amount * qty, 2)
        if status == 'verified' and not (c.category in ('flight', 'accommodation') and _unit_ok(prices, cur, c.unit_amount)):
            if c.category in ('flight', 'accommodation'):
                status = 'unverified'
                notes.append(f'"{c.label}": amount does not match any price returned by a search tool, so it is not counted.')
        if status == 'verified' and c.category == 'accommodation' and qty != 1:
            status = 'estimated'                    # nightly price x nights is an estimate, not confirmed multi-night availability
        if status == 'verified' and c.basis not in ('round_trip', 'one_way_outbound', 'one_way_return', 'stay_total', 'per_night', 'per_person', 'per_room', 'fixed'):
            status = 'unverified'
        if amount is None or not cur:
            status = 'missing' if status != 'unverified' else status
            amount = None if status in ('missing', 'unverified') else amount
        if status == 'unverified':
            amount = None
        comps.append({'label': c.label, 'category': c.category, 'basis': c.basis, 'currency': cur, 'unit_amount': c.unit_amount, 'quantity': qty,
                      'amount': amount, 'status': status, 'source': c.source, 'note': c.note})
    counted = [c for c in comps if c['amount'] is not None and c['status'] in ('verified', 'estimated')]
    subtotals = {}
    for c in counted:
        subtotals[c['currency']] = round(subtotals.get(c['currency'], 0) + c['amount'], 2)
    missing = [c['label'] for c in comps if c['status'] in ('missing', 'unverified')] + list(option.missing_components or [])
    estimated = any(c['status'] == 'estimated' for c in counted)
    total = None
    if len(subtotals) == 1 and not missing and counted:
        total = {'amount': next(iter(subtotals.values())), 'currency': next(iter(subtotals)), 'estimated': estimated}
    if len(subtotals) > 1:
        notes.append('Components use different currencies; no exchange rate was supplied, so they are not added together.')
    return {'components': comps, 'known_subtotals': subtotals, 'estimated_total': total, 'missing': missing,
            'complete': total is not None, 'notes': notes}
