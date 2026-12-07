"""Cost-conscious Japan hotel search via the Data Mill Jalan Actor."""
import difflib
import json
import os
import sqlite3
import time
import unicodedata
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from dotenv import load_dotenv
from agents import function_tool

load_dotenv(Path(__file__).resolve().parents[1] / '.env')
URL = 'https://api.apify.com/v2/actors/datamill~jalan-hotel-scraper/run-sync-get-dataset-items'
FIXTURE = {'name': 'サンシャインシティプリンスホテル', 'area': '東京 > 池袋・目白・板橋・赤羽', 'rating': 4.1, 'reviewCount': 3985, 'lowestPriceYen': 25430, 'priceFromYen': 25430, 'priceToYen': 25430, 'checkInDate': '2027-05-10', 'address': '東京都豊島区東池袋３−１−５', 'hotelUrl': 'https://www.jalan.net/yad371478/'}
FIELDS = tuple(FIXTURE)


def _norm(text):
    t = unicodedata.normalize('NFKC', text or '').lower()
    return ''.join(ch for ch in t if ch.isalnum())


def _prices(h):
    return [h[k] for k in ('lowestPriceYen', 'priceFromYen', 'priceToYen') if isinstance(h.get(k), (int, float))]


def match_hotel(keyword, row, specific):
    """Is this returned property the one asked for? An API success is not a property match.
    Returns (status, reason): matched | area_match | nearby_alternative | rejected."""
    q, name = _norm(keyword), _norm(row.get('name'))
    place = _norm(f"{row.get('area', '')} {row.get('address', '')}")
    if not specific:
        return ('area_match', 'keyword found in the returned area/address') if q and q in place + name else ('nearby_alternative', 'area/address does not mention the requested location; verify distance')
    if q and q in name:
        return 'matched', 'requested name found in the returned name'
    sm = difflib.SequenceMatcher(None, q, name)
    covered = sum(b.size for b in sm.get_matching_blocks())
    if covered / max(len(q), 1) < 0.6:
        return 'rejected', 'returned name does not correspond to the requested property'
    # Parts of the request missing from the returned name (typically the district) must appear in its area/address.
    leftovers, pos = [], 0
    for blk in sm.get_matching_blocks():
        if blk.a > pos: leftovers.append(q[pos:blk.a])
        pos = blk.a + blk.size
    if pos < len(q): leftovers.append(q[pos:])
    leftovers = [x for x in leftovers if x]
    if all(x in place for x in leftovers):
        return 'matched', 'name matches and the remaining part of the request is found in the area/address'
    return 'rejected', f"requested location part ({', '.join(leftovers)}) is not in the returned area/address; likely a different property"


def screen(keyword, rows, specific, limit):
    """Split actor rows into verified properties and rejected candidates (rejected ones never carry a price)."""
    kept, rejected = [], []
    for r in rows:
        status, reason = match_hotel(keyword, r, specific)
        if status == 'rejected':
            rejected.append({'name': r.get('name'), 'area': r.get('area'), 'address': r.get('address'), 'match_status': status, 'reason': reason})
        else:
            kept.append({**{k: r.get(k) for k in FIELDS}, 'match_status': status, 'match_reason': reason, 'price_available': bool(_prices(r))})
    if specific and len(kept) > 1:
        areas = {_norm(h.get('area')) for h in kept}
        if len(areas) > 1:     # same name in several places: do not guess
            return [], rejected, [{k: h.get(k) for k in ('name', 'area', 'address', 'hotelUrl')} for h in kept]
    return kept[:limit], rejected, []


def _screened_result(base, keyword, rows, specific, limit, extra):
    kept, rejected, ambiguous = screen(keyword, rows, specific, limit)
    if ambiguous: status, msg = 'ambiguous_hotel', 'Several properties match the name in different places; ask which one. No price is shown for any of them.'
    elif not kept and specific: status, msg = 'no_matching_hotel', ('The search returned properties, but none is the requested hotel. Do not use or quote their prices.' if rows else 'No results is not proof of no availability.')
    elif not kept: status, msg = 'ok', 'No results is not proof of no availability.'
    else: status, msg = 'ok', ('Verify availability and price on the hotel page.' if any(h['price_available'] for h in kept) else 'Matched property has no price in the result.')
    return {**base, **extra, 'status': status, 'api_status': 'ok', 'hotels': kept, 'rejected_candidates': rejected, 'ambiguous_candidates': ambiguous, 'message': msg}


def _json(value):
    return json.dumps(value, ensure_ascii=False)


def _error(message):
    return _json({'status': 'error', 'message': message})


def _search(keyword: str, check_in: str, check_out: str, adults: int = 1,
            rooms: int = 1, specific_hotel: bool = False, max_hotels: int | None = None) -> str:
    keyword = ' '.join(unicodedata.normalize('NFKC', keyword).split())
    try:
        start, end = date.fromisoformat(check_in), date.fromisoformat(check_out)
        nights = (end - start).days
        if not keyword or start < datetime.now(ZoneInfo('Asia/Tokyo')).date() or not 1 <= nights <= 14:
            return _error('Provide a Japanese hotel/area keyword, future or current JST check-in, and 1–14 nights.')
        if not 1 <= adults <= 9 or not 1 <= rooms <= 9:
            return _error('Adults and rooms must each be 1–9.')
        limit = max_hotels if max_hotels is not None else 3
        if not 1 <= limit <= 5:
            return _error('max_hotels must be 1–5; default is 3 candidates so the exact property can be verified.')
    except ValueError:
        return _error('Dates must use YYYY-MM-DD.')
    payload = {'keyword': keyword, 'checkInDate': start.isoformat(), 'nights': nights,
               'adults': adults, 'rooms': rooms, 'maxHotels': limit}
    mode = os.getenv('HOTEL_MODE', 'mock').lower()
    base = {'source': 'Jalan via Apify', 'requested_stay': payload,
            'requested_checkout': end.isoformat(), 'currency': 'JPY',
            'price_note': 'Reported nightly price fields; per-person/per-room basis, taxes, full-stay total and continuous availability are not verified. Do not multiply into a confirmed total.',
            'searched_nights': nights, 'multi_night_note': ('One request covers the whole stay, but the source fields do not say whether prices are per night, per person, per room or the stay total; availability on every night is not confirmed.' if nights > 1 else 'Single-night search.'),
            'location_note': 'Area results may include nearby districts; verify addresses and exact named-hotel match.'}
    if mode == 'mock':
        # Only the actual supplied sample, not fabricated quotes for other requests.
        matches = keyword in ('サンシャインシティプリンスホテル', 'Sunshine City Prince Hotel') and start.isoformat() == '2027-05-10' and nights == 7 and adults == 1 and rooms == 1
        return _json({**base, 'status': 'mock', 'retrieved_at_utc': datetime.now(timezone.utc).isoformat(), 'hotels': [{**FIXTURE, 'match_status': 'matched', 'match_reason': 'offline fixture', 'price_available': True}] if matches else [],
                      'rejected_candidates': [], 'ambiguous_candidates': [], 'api_status': 'ok', 'mock': True,
                      'message': 'Offline test fixture only, not a live quote. Other search inputs have no fixture.', 'api_called': False})
    if mode != 'live':
        return _error('HOTEL_MODE must be mock or live.')
    token = os.getenv('APIFY_API_TOKEN')
    if not token:
        return _error('APIFY_API_TOKEN is missing.')
    # Reserve the maximum possible run charge, not an estimate of actual billing.
    # Two cents of headroom above the advertised one cent per result.
    cap_cents = limit + 2
    try:
        daily = int(os.getenv('HOTEL_DAILY_BUDGET_CENTS', '25'))
        monthly = int(os.getenv('HOTEL_MONTHLY_BUDGET_CENTS', '400'))
        db_path = Path(os.getenv('HOTEL_CACHE_DB', str(Path(__file__).resolve().parents[1] / 'data' / 'hotel_cache.sqlite3')))
        db_path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(db_path, timeout=15)
        try:
            db.execute('CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, ts REAL, result TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS reservations (day TEXT, cents INTEGER)')
            db.execute('CREATE TABLE IF NOT EXISTS pending (key TEXT PRIMARY KEY, ts REAL)')
            db.commit()
            key = json.dumps(payload, sort_keys=True, ensure_ascii=False)
            now = time.time()
            day = datetime.now(timezone.utc).date().isoformat()
            db.execute('BEGIN IMMEDIATE')
            cached = db.execute('SELECT ts,result FROM cache WHERE key=?', (key,)).fetchone()
            if cached and now - cached[0] < 3600:
                return _json({**json.loads(cached[1]), 'cached': True, 'api_called': False})
            pending = db.execute('SELECT ts FROM pending WHERE key=?', (key,)).fetchone()
            if pending and now - pending[0] < 3600:
                return _error('Identical query recently started or failed; do not retry for one hour. Check Apify Console if necessary.')
            used_day = db.execute('SELECT COALESCE(SUM(cents),0) FROM reservations WHERE day=?', (day,)).fetchone()[0]
            used_month = db.execute('SELECT COALESCE(SUM(cents),0) FROM reservations WHERE substr(day,1,7)=?', (day[:7],)).fetchone()[0]
            if used_day + cap_cents > daily or used_month + cap_cents > monthly:
                return _error('Local hotel search budget reached. Reuse results or explain the limitation; do not retry.')
            db.execute('INSERT INTO reservations VALUES (?,?)', (day, cap_cents))
            db.execute('INSERT OR REPLACE INTO pending VALUES (?,?)', (key, now))
            db.commit()
            try:
                response = requests.post(URL, headers={'Authorization': f'Bearer {token}'},
                    params={'maxTotalChargeUsd': f'{cap_cents / 100:.2f}', 'timeout': 90,
                            'restartOnError': 'false', 'format': 'json'},
                    json=payload, timeout=(10, 120))
                if not response.ok:
                    return _error(f'Apify HTTP {response.status_code}. Do not automatically retry; a run may have been charged. Check Apify Console.')
                rows = response.json()
                if not isinstance(rows, list) or any(not isinstance(r, dict) or not r.get('name') for r in rows):
                    return _error('Unexpected Actor output. Check Apify Console; do not automatically retry.')
            except (requests.RequestException, ValueError):
                return _error('Apify request failed or timed out. A run may still have been charged; do not retry automatically.')
            result = _screened_result(base, keyword, rows, specific_hotel, limit,
                                      {'retrieved_at_utc': datetime.now(timezone.utc).isoformat(), 'cached': False,
                                       'api_called': True, 'reserved_budget_usd': cap_cents / 100})
            db.execute('INSERT OR REPLACE INTO cache VALUES (?,?,?)', (key, time.time(), _json(result)))
            db.execute('DELETE FROM pending WHERE key=?', (key,))
            db.commit()
            return _json(result)
        finally:
            db.close()
    except (OSError, sqlite3.Error, ValueError):
        return _error('Local hotel budget/cache configuration failed. No automatic retry.')


@function_tool
def search_japan_hotels(keyword: str, check_in: str, check_out: str, adults: int = 1,
                        rooms: int = 1, specific_hotel: bool = False, max_hotels: int | None = None) -> str:
    """Search Japanese hotels on Jalan for a specified stay, returning advertised prices and ratings.

    Use Japanese keywords: translate Chinese/English hotel or area names to their official Japanese names.
    Search a named hotel with specific_hotel=True, or an area. Up to three candidates are retrieved; each is verified against the
    requested name/location. Status ok = a matching property was found; no_matching_hotel / ambiguous_hotel = it was not (never quote
    prices of rejected properties). The same name in different places is ambiguous: ask the user.
    Only search when hotel information is needed. Reuse prior matching results, skip confirmed bookings,
    and shortlist dates with free tools first when consistent with user priorities. Do not sweep every date.
    Do not retry failed or budget-blocked searches automatically. Mock results are not live quotes.
    Verify name and address; never infer full-stay price or guaranteed availability from nightly fields.

    Args:
        keyword: Japanese hotel name or area, e.g. 池袋.
        check_in: Check-in date YYYY-MM-DD (Japan time).
        check_out: Check-out date YYYY-MM-DD, 1–14 nights after check-in.
        adults: Total adult guests, 1–9.
        rooms: Number of rooms, 1–9.
        specific_hotel: True for a named hotel rather than an area.
        max_hotels: Optional result count, 1–5; increase only when needed.
    """
    return _search(keyword, check_in, check_out, adults, rooms, specific_hotel, max_hotels)
