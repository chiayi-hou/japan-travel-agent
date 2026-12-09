"""Parameterized monthly aggregates and verified table projection for the Conditions Agent.
"""
import json
import re
from calendar import month_name
from schemas import TravelOutput, WorkspaceBlock
from runtime.local_actions import MONTHS
from runtime.research_scope import positive_text, sql_only_task

# Separate aggregates avoid accidentally joining nationwide and prefecture raw rows.
PRICE_SQL = '''SELECT month, AVG(relative_price_index) AS mean_index,
       COUNT(relative_price_index) AS observations, MIN(year) AS first_year, MAX(year) AS last_year
FROM hotel_price_index
WHERE year BETWEEN ? AND ? AND month IN (?, ?) AND relative_price_index IS NOT NULL
GROUP BY month ORDER BY month'''
OCCUPANCY_SQL = '''SELECT month, AVG(room_occupancy_pct) AS mean_occupancy_pct,
       COUNT(room_occupancy_pct) AS observations, MIN(year) AS first_year, MAX(year) AS last_year
FROM accommodation_monthly
WHERE year BETWEEN ? AND ? AND month IN (?, ?) AND prefecture = ? AND room_occupancy_pct IS NOT NULL
GROUP BY month ORDER BY month'''


def comparison_spec(message, trip, mappings):
    """Only straightforward two-month price-index + occupancy comparisons with a clear geography.
    Do not reinterpret an explicit hotel-specific or multi-region question.
    """
    s=positive_text(message)
    if not sql_only_task(s) or not re.search(r'\b(?:historical(?:ly)?|local database|sql[- ]only)\b',s,re.I):return None
    if not re.search(r'\b(?:accommodation|hotel|lodging)\s+(?:prices?|price index|costs?)\b',s,re.I):return None
    if not re.search(r'\b(?:room\s+)?occupancy(?:\s+rates?)?\b',s,re.I):return None
    if not re.search(r'\b(?:compare|comparison|versus|vs\.?)\b',s,re.I):return None
    if re.search(r'\b(?:guest nights?|bed utilization|public holidays?|weather|recommend|forecast|specific hotel|week(?:ly)?|daily|neighborhood|district|ranking|rank|median|weighted|year[- ]by[- ]year|trend over|national occupancy|nationwide occupancy)\b',s,re.I):return None
    months=[]
    # Avoid matching the verb 'may' except in an explicit comparison position.
    for m in re.finditer(r'\b(?:'+ '|'.join(sorted(MONTHS,key=len,reverse=True))+r')\b',s,re.I):
        if m[0].lower()=='may' and not (m[0]=='May' or re.search(r'\b(?:between|and|vs|versus|to|in|with)\s*$',s[:m.start()],re.I)):continue
        n=MONTHS[m[0].lower()]
        if n not in months:months.append(n)
    if len(months)!=2:return None
    # Explicit year range or single reference year is supported; never silently ignore years.
    ys=[int(y) for y in re.findall(r'\b20\d{2}\b',s)]
    if not ys:lo,hi=2023,2025
    elif len(ys)==1:lo=hi=ys[0]
    elif len(ys)==2 and re.search(r'\b'+str(ys[0])+r'\s*(?:[-–—]|to|through)\s*'+str(ys[1])+r'\b',s,re.I):lo,hi=ys
    else:return None
    if not 2019<=lo<=hi<=2025:return None
    if re.search(r'\b(?:last|past|previous|recent)\s+\d+\s+years\b|\b(?:all available years|all years|pre-pandemic|post-pandemic)\b',s,re.I):return None
    table=next((t for t in (mappings or {}).get('tables',[]) if t['table']=='accommodation_monthly'),{})
    names=next((c.get('enum_values',[]) for c in table.get('columns',[]) if c['name']=='prefecture'),[])
    # Only exact mapped prefectures. If the current request explicitly mentions one, use it.
    specified=[p for p in names if re.search(r'(?<!\w)'+re.escape(p)+r'(?!\w)',s,re.I)]
    if len(specified)>1:return None
    if specified:pref=specified[0]
    else:
        pref=next((p for p in names if p.casefold()==trip.destination.strip().casefold()),None)
    if not pref:return None
    if re.search(r'\b(?:all prefectures|across Japan|nationwide room|national room|Japan[- ]wide occupancy|occupancy (?:in|across|throughout) Japan)\b',s,re.I):return None
    return {'months':months,'prefecture':pref,'first_year':lo,'last_year':hi}


def comparison_output(spec, prices, occupancy):
    months=spec['months'];pref=spec['prefecture'];lo,hi=spec['first_year'],spec['last_year']
    def unpack(data):
        return {int(row[0]):row[1:] for row in data.get('rows',[]) if len(row)>=5 and row[0] in months and row[1] is not None}
    p,o=unpack(prices),unpack(occupancy)
    def value(rows,m,suffix):
        if m not in rows:return 'Unavailable'
        v,n,a,b=rows[m]
        coverage=f'{n} annual observation'+('s' if n!=1 else '')
        if n!=hi-lo+1 or a!=lo or b!=hi:coverage+=f'; {a}–{b}' if a!=b else f'; {a}'
        return f'{v:.2f}{suffix} ({coverage})'
    rows=[[month_name[m],value(p,m,''),value(o,m,'%')] for m in months]
    period=str(lo) if lo==hi else f'{lo}–{hi}'
    facts=[]
    if all(m in p for m in months):
        a,b=months;d=p[b][0]-p[a][0]
        direction='higher' if d>0 else 'lower' if d<0 else 'equal'
        facts.append(f'The nationwide accommodation price index averaged {p[a][0]:.2f} in {month_name[a]} and {p[b][0]:.2f} in {month_name[b]}'+(f' ({month_name[b]} was {abs(d):.2f} index points {direction})' if d else ' (equal)')+'.')
    elif p:facts.append('Some monthly accommodation price-index values are missing.')
    else:facts.append('The historical accommodation price-index query did not return usable values.')
    if all(m in o for m in months):
        a,b=months;d=o[b][0]-o[a][0]
        direction='higher' if d>0 else 'lower' if d<0 else 'equal'
        facts.append(f'{pref} room occupancy averaged {o[a][0]:.2f}% in {month_name[a]} and {o[b][0]:.2f}% in {month_name[b]}'+(f' ({month_name[b]} was {abs(d):.2f} percentage points {direction})' if d else ' (equal)')+'.')
    elif o:facts.append(f'Some monthly room occupancy values for {pref} are missing.')
    else:facts.append(f'The historical room occupancy query for {pref} did not return usable values.')
    caveat='Nationwide monthly price index (annual average = 100), not a local hotel quote. Occupancy is a simple mean of the available annual monthly prefecture-level percentages; not a daily crowd count. Missing values are excluded, not treated as zero.'
    if lo<=2022 and hi>=2020:caveat+=' The period includes atypical pandemic years (2020–2022).'
    title=f'Historical accommodation prices and room occupancy: {month_name[months[0]]} vs {month_name[months[1]]}'
    blocks=[WorkspaceBlock(kind='table',section='historical',subsection='occupancy',title=title,description=f'Reference years: {period}. Source: local travel.duckdb, hotel_price_index and accommodation_monthly.',columns=['Month','Nationwide relative price index (mean)',f'{pref} room occupancy (mean)'],rows=rows,caveat=caveat)] if p or o else []
    return TravelOutput(reply=f'Using historical local data for {period}: '+' '.join(facts)+(' See the comparison in Historical Insights. These are not live prices or daily predictions.' if blocks else ' No verified comparison is available.'),workspace_action='replace' if blocks else 'keep',blocks=blocks)




def verified_comparison_output(message, trip, mappings, calls):
    """Project exact aggregates already returned to Conditions, never run a new query."""
    spec = comparison_spec(message, trip, mappings)
    if not spec or not re.search(r'\b(?:table|visuali[sz]e)\b', message, re.I): return None
    if re.search(r'\b(?:chart|graph)\b', message, re.I) and not re.search(r'\btable\b', message, re.I): return None
    for call in reversed(calls):
        if call.get('name') != 'compare_monthly_accommodation' or not call.get('agent','').startswith('Conditions Agent'): continue
        try: d = json.loads(call.get('result') or '{}')
        except (ValueError, TypeError): continue
        if not isinstance(d, dict): continue
        scope = d.get('scope') or {}
        if not isinstance(scope, dict): continue
        if any(scope.get(k) != spec[k] for k in ('prefecture','first_year','last_year')) or sorted(scope.get('months') or []) != sorted(spec['months']): continue
        output = comparison_output(spec, d.get('price_index_sql_result') or {}, d.get('room_occupancy_sql_result') or {})
        if output.blocks: return output
    return None
