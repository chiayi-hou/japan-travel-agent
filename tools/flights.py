"""Read-only Google Flights searches with local quota and cache controls."""
import os
import json
import re
import sqlite3
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from dotenv import load_dotenv
from agents import function_tool

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / '.env')
DB = ROOT / 'data' / 'flight_cache.sqlite3'
URL = 'https://serpapi.com/search.json'
TTL = 3600


def _date(value):
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        raise ValueError('Use YYYY-MM-DD dates.')
    return date.fromisoformat(value)


def _base(engine, departure_id, arrival_id, adults, travel_class, stops, currency, children):
    def airports(s):
        parts = [p.strip().upper() for p in s.split(',')]
        if not all(re.fullmatch('[A-Z]{3}', p) for p in parts):
            raise ValueError('Use IATA airport codes, optionally comma separated.')
        return ','.join(sorted(set(parts)))
    if not 1 <= adults <= 9 or not 0 <= children <= 8 or adults + children > 9:
        raise ValueError('Specify 1–9 travelers, including at least one adult.')
    if travel_class not in (1,2,3,4) or stops not in (0,1,2,3):
        raise ValueError('Invalid travel_class or stops.')
    if not re.fullmatch('[A-Z]{3}', currency.upper()):
        raise ValueError('Use a three-letter currency code.')
    return dict(engine=engine, departure_id=airports(departure_id), arrival_id=airports(arrival_id), adults=adults, children=children, travel_class=travel_class, stops=stops, currency=currency.upper(), hl='en', gl='us')


def _mock(p):
    # Synthetic fixtures, not scraped or bookable fares.
    if p['engine'] == 'google_flights_calendar':
        start, end = _date(p['date_range_start']), _date(p['date_range_end'])
        rows = []
        for i in range((end-start).days+1):
            d = start + timedelta(days=i)
            row = {'outbound_date': str(start if p.get('fixed_outbound_date') else d), 'price': 900+(i%7)*25}
            if p['type']==1:
                if p.get('fixed_outbound_date') and d <= start: continue
                row['return_date'] = str(d if p.get('fixed_outbound_date') else d+timedelta(days=p['round_trip_days']))
            rows.append(row)
        return {'prices':rows}
    returning = bool(p.get('departure_token'))
    origin = p['arrival_id'] if returning else p['departure_id']
    dest = p['departure_id'] if returning else p['arrival_id']
    d = _date(p['return_date'] if returning else p['outbound_date'])
    row = {'price': 950, 'total_duration': 840, 'flights':[{'airline':'Synthetic test airline','flight_number':'TEST1','departure_airport':{'id':origin.split(',')[0],'time':f'{d} 10:00'},'arrival_airport':{'id':dest.split(',')[0],'time':f'{d+timedelta(days=1)} 00:00'}}]}
    if p['type']==1 and not returning: row['departure_token']='mock-only-token'
    return {'best_flights':[row]}


def _request(p):
    mode = os.getenv('FLIGHT_MODE','mock').lower()
    if mode == 'mock':
        return _mock(p), {'mode':'mock','retrieved_at':datetime.now(timezone.utc).isoformat(),'warning':'Synthetic test data; not real fares or schedules.'}
    if mode != 'live': raise ValueError('FLIGHT_MODE must be mock or live.')
    key = os.getenv('SERPAPI_API_KEY')
    if not key: raise ValueError('SERPAPI_API_KEY is missing.')
    if p.get('departure_token') == 'mock-only-token': raise ValueError('Mock tokens cannot be used in live mode.')
    now = time.time()
    k = json.dumps(p,sort_keys=True,separators=(',',':'))
    DB.parent.mkdir(parents=True,exist_ok=True)
    # Reserve a request before sending, including failures; serialize local calls.
    with sqlite3.connect(DB,timeout=90) as db:
        db.execute('CREATE TABLE IF NOT EXISTS cache (k TEXT PRIMARY KEY, ts REAL, payload TEXT)')
        db.execute('CREATE TABLE IF NOT EXISTS usage (ts REAL)')
        db.execute('BEGIN IMMEDIATE')
        now = time.time()
        hit = db.execute('SELECT ts,payload FROM cache WHERE k=? AND ts>?',(k,now-TTL)).fetchone()
        if hit:
            return json.loads(hit[1]), {'mode':'live','cache_hit':True,'retrieved_at':datetime.fromtimestamp(hit[0],timezone.utc).isoformat()}
        local = datetime.fromtimestamp(now,ZoneInfo('America/New_York'))
        limits = [(now-3600,'HOURLY',10),(local.replace(hour=0,minute=0,second=0,microsecond=0).timestamp(),'DAILY',20),(local.replace(day=1,hour=0,minute=0,second=0,microsecond=0).timestamp(),'MONTHLY',200)]
        for start,label,default in limits:
            cap = int(os.getenv(f'FLIGHT_{label}_LIMIT',str(default)))
            if db.execute('SELECT COUNT(*) FROM usage WHERE ts>=?',(start,)).fetchone()[0]>=cap:
                raise ValueError(f'Local {label.lower()} flight request budget exhausted.')
        db.execute('INSERT INTO usage VALUES (?)',(now,))
        db.commit()
    try:
        r=requests.get(URL,params={**p,'api_key':key},timeout=60)
        if not r.ok: raise ValueError(f'SerpApi HTTP {r.status_code}; no automatic retry.')
        data=r.json()
    except requests.RequestException:
        raise ValueError('SerpApi network request failed; no automatic retry.') from None
    if not isinstance(data, dict):
        raise ValueError(
            'SerpApi returned an invalid response.'
        )

    if data.get('error'):
        error = str(data['error']).replace(key, '[redacted]')
        raise ValueError(
            f'SerpApi error: {error[:300]}; no automatic retry.'
        )

    if data.get('search_metadata', {}).get('status') in ('Error', 'Processing'):
        status = data.get('search_metadata', {}).get('status')
        raise ValueError(
            f'SerpApi search status: {status}; no automatic retry.'
        )
    # Store only necessary response fields; never cache request credentials or metadata URLs.
    data={k:data[k] for k in ('prices','best_flights','other_flights') if k in data}
    ts=time.time()
    with sqlite3.connect(DB) as db:
        db.execute('INSERT OR REPLACE INTO cache VALUES (?,?,?)',(k,ts,json.dumps(data)))
        db.execute('DELETE FROM cache WHERE ts<?',(ts-TTL,))
    return data, {'mode':'live','cache_hit':False,'retrieved_at':datetime.fromtimestamp(ts,timezone.utc).isoformat()}


# departure_token -> the exact search that produced it. SerpApi returns the return-leg options when the SAME search
# (same airports in the SAME direction, same dates and filters) is repeated with departure_token, so the backend
# rebuilds those parameters itself instead of trusting the model to reconstruct them (reversing the route is an error).
TOKEN_SEARCH = {}
TOKEN_FIELDS = ('departure_id', 'arrival_id', 'outbound_date', 'return_date', 'adults', 'children', 'travel_class', 'stops', 'currency')
NONSTOP = 1        # SerpApi Google Flights `stops`: 0 any (default), 1 nonstop only, 2 one stop or fewer, 3 two stops or fewer


def _remember_tokens(rows, search):
    for r in rows:
        if r.get('departure_token'):
            TOKEN_SEARCH[r['departure_token']] = search
    if len(TOKEN_SEARCH) > 500:
        for k in list(TOKEN_SEARCH)[:100]: TOKEN_SEARCH.pop(k, None)


def _calendar(departure_id, arrival_id, start_date, end_date, round_trip_days=7, one_way=False, fixed_outbound=False, adults=1, children=0, travel_class=1, stops=0, currency='USD'):
    p=_base('google_flights_calendar',departure_id,arrival_id,adults,travel_class,stops,currency,children)
    a,b=_date(start_date),_date(end_date)
    if a<date.today() or not 0<=(b-a).days<62: raise ValueError('Use a future date range of at most 62 inclusive days.')
    if one_way and fixed_outbound: raise ValueError('Fixed outbound requires round trip.')
    p.update(type=2 if one_way else 1,date_range_start=str(a),date_range_end=str(b))
    if not one_way:
        if fixed_outbound: p['fixed_outbound_date']='true'
        else:
            if not 1<=round_trip_days<=90: raise ValueError('Trip length must be 1–90 days.')
            p['round_trip_days']=round_trip_days
    data,meta=_request(p)
    rows=[{k:r[k] for k in ('outbound_date','return_date','price','low_price') if k in r} for r in data.get('prices',[]) if isinstance(r.get('price'),(int,float))]
    rows.sort(key=lambda r:(r.get('outbound_date',''),r.get('return_date','')))
    basis='one_way' if one_way else 'round_trip_for_this_date_pair'
    return {**meta,'source':'Google Flights via SerpApi','query':p,'currency':currency.upper(),'travelers':{'adults':adults,'children':children},'price_basis':basis,'search_kind':'calendar','nonstop_filter':('requested; the calendar endpoint is not documented to apply it, so verify with a detailed search' if stops==NONSTOP else 'not requested'),'prices':rows,'cheapest_options':sorted(rows,key=lambda r:r['price'])[:5],'warning_price':'Calendar quotes are current estimates, not future fare predictions or confirmed availability. Departure and return dates are local to the origin of each leg; verify Japan arrival dates separately.'}


def _flights(departure_id,arrival_id,outbound_date,return_date=None,adults=1,children=0,travel_class=1,stops=0,currency='USD',departure_token=None,sort_by=1,max_results=5):
    derived=None
    if departure_token:
        orig=TOKEN_SEARCH.get(departure_token)
        if orig is None: raise ValueError('Unknown departure_token. Run the round-trip outbound search first (with return_date) and use a departure_token from its results; return options are fetched with the same airports in the same direction, not reversed.')
        given=dict(zip(TOKEN_FIELDS,(departure_id,arrival_id,outbound_date,return_date,adults,children,travel_class,stops,currency)))
        derived={k:orig[k] for k in TOKEN_FIELDS if str(orig.get(k)).upper()!=str(given[k]).upper() and given[k] not in (None,'')}   # model-supplied values that differed
        departure_id,arrival_id,outbound_date,return_date,adults,children,travel_class,stops,currency=(orig[k] for k in TOKEN_FIELDS)
    p=_base('google_flights',departure_id,arrival_id,adults,travel_class,stops,currency,children)
    a=_date(outbound_date)
    if a<date.today() or (return_date and _date(return_date)<=a): raise ValueError('Check flight dates.')
    if departure_token and not return_date: raise ValueError('Return token requires round-trip dates.')
    if sort_by not in range(1,7) or not 1<=max_results<=10: raise ValueError('Invalid sorting or result limit (1–10).')
    p.update(type=1 if return_date else 2,outbound_date=str(a),sort_by=sort_by)
    if return_date: p['return_date']=return_date
    if departure_token: p['departure_token']=departure_token
    if departure_token and derived: meta_extra={'params_restored_from_outbound_search':sorted(derived)}
    else: meta_extra={}
    data,meta=_request(p)
    meta={**meta,**meta_extra}
    rows=[]
    for group in ('best_flights','other_flights'):
        for r in data.get(group,[]):
            legs=[{k:f[k] for k in ('departure_airport','arrival_airport','airline','flight_number','duration','travel_class','airplane','overnight','extensions') if k in f} for f in r.get('flights',[])]
            item={k:r[k] for k in ('price','total_duration','layovers','departure_token') if k in r}
            item.update(segments=legs,stops=max(0,len(legs)-1),group=group,nonstop=len(legs)==1)
            if legs:
                dep,arr=legs[0].get('departure_airport',{}),legs[-1].get('arrival_airport',{})
                item.update(departs_local=dep.get('time'),arrives_local=arr.get('time'),arrival_airport_code=arr.get('id'))
                try: item['arrival_date_offset_days']=(datetime.fromisoformat(arr['time']).date()-datetime.fromisoformat(dep['time']).date()).days
                except (KeyError,ValueError,TypeError): pass
            rows.append(item)
    search={k:v for k,v in zip(TOKEN_FIELDS,(p['departure_id'],p['arrival_id'],str(a),return_date,adults,children,travel_class,stops,currency.upper()))}
    if not departure_token: _remember_tokens(rows,search)
    if sort_by==2: rows.sort(key=lambda r:r.get('price') if isinstance(r.get('price'),(int,float)) else float('inf'))
    return {**meta,'source':'Google Flights via SerpApi','currency':currency.upper(),'travelers':{'adults':adults,'children':children},'requested':{'outbound_date':str(a),'return_date':return_date},'price_basis':('round_trip_total_for_selected_outbound_and_return' if departure_token else 'round_trip_quote_for_outbound_selection_not_final' if return_date else 'one_way'),'passenger_basis_note':'Source does not state whether the price is per person or for all travelers; the search was for the travelers shown.','baggage_note':'Baggage is reported only when present in segment extensions; otherwise unknown.','stage':'return_options' if departure_token else ('outbound_options' if return_date else 'one_way'),'options':rows[:max_results],'returned_count':min(len(rows),max_results),'nonstop_requested':stops==NONSTOP,'nonstop_count':sum(1 for r in rows[:max_results] if r['nonstop']),'connecting_count':sum(1 for r in rows[:max_results] if not r['nonstop']),'nonstop_note':'`nonstop` is computed from the returned segments (one segment = nonstop), not from the search filter.','warning_price':'Prices can change. Round-trip outbound quotes are not a fully selected itinerary; use the matching departure_token only when needed. Do not add outbound and return round-trip quotes together.'}


@function_tool
def search_flight_calendar(departure_id:str,arrival_id:str,start_date:str,end_date:str,round_trip_days:int=7,one_way:bool=False,fixed_outbound:bool=False,adults:int=1,children:int=0,travel_class:int=1,stops:int=0,currency:str='USD')->str:
    """Compare current flight quotes across flexible dates in one request (use this first when dates are flexible). Use IATA codes, comma separated for several airports (TPE,TSA / HND,NRT). Dates YYYY-MM-DD. round_trip_days = gap between outbound and return DEPARTURE dates, not hotel nights. fixed_outbound keeps start_date as departure and varies return dates. travel_class: 1 economy, 2 premium economy, 3 business, 4 first. stops: 0 any (default), 1 NONSTOP ONLY, 2 at most one stop, 3 at most two. Each price belongs to its (outbound, return) pair. Calendar quotes are estimates with no arrival date or itinerary, and the nonstop filter is not confirmed for this endpoint. Do not search confirmed bookings; do not retry failed paid calls. Mock results are synthetic."""
    try: return json.dumps(_calendar(departure_id,arrival_id,start_date,end_date,round_trip_days,one_way,fixed_outbound,adults,children,travel_class,stops,currency),ensure_ascii=False)
    except (ValueError,sqlite3.Error) as e: return json.dumps({'error':str(e)})


@function_tool
def search_flights(departure_id:str,arrival_id:str,outbound_date:str,return_date:str|None=None,adults:int=1,children:int=0,travel_class:int=1,stops:int=0,currency:str='USD',departure_token:str|None=None,sort_by:int=1,max_results:int=5)->str:
    """Detailed flights for one selected date pair. IATA codes, comma separated for several airports. stops: 0 any (default), 1 NONSTOP ONLY, 2 at most one stop, 3 at most two; each option has `nonstop`, computed from its segments, so check it rather than trusting the filter. travel_class 1-4. sort_by: 1 top, 2 price, 3 departure, 4 arrival, 5 duration, 6 emissions.
    ROUND TRIP = two calls. (1) Outbound call: origin->destination, outbound_date, return_date; prices are round-trip quotes for that outbound, not final. (2) Return call: pass ONLY departure_token from the chosen outbound option (other arguments may be left as they are: the backend restores the original airports in the original direction, dates and filters; never swap origin and destination). The return result's price is the total for the selected pair; never add outbound and return prices. One-way: omit return_date. Use only shortlisted date pairs, reuse results, no retries."""
    try: return json.dumps(_flights(departure_id,arrival_id,outbound_date,return_date,adults,children,travel_class,stops,currency,departure_token,sort_by,max_results),ensure_ascii=False)
    except (ValueError,sqlite3.Error) as e: return json.dumps({'error':str(e)})
