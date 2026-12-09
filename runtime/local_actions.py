"""Small, deterministic state edits. Complex or ambiguous language stays with the Writer.
No model calls, network requests, inferred bookings, or silent context changes.
"""
import re
from datetime import date
from calendar import month_name, month_abbr
from schemas import TravelOutput, CalendarChange, ContextChange

MONTHS = {name.lower(): i for i in range(1,13) for name in (month_name[i],month_abbr[i])}
MONTHS['sept'] = 9
_MONTH = r'(?:' + '|'.join(sorted(MONTHS,key=len,reverse=True)) + r')'
_DATE = rf'(?:\d{{4}}-\d{{2}}-\d{{2}}|{_MONTH}\s+\d{{1,2}}(?:,?\s+\d{{4}})?)'
_NO_RESEARCH_END = re.compile(r'\s*(?:[.!]\s*)?(?:no research is needed|no research needed|no new research|do not perform (?:any )?(?:new )?research|do not search)[.!]?\s*$',re.I)


def clean_request(message):
    return _NO_RESEARCH_END.sub('',(message or '').strip()).strip().rstrip('.!?').strip()


def explicit_date(text, default_year=None):
    text = text.strip()
    try:
        if re.fullmatch(r'\d{4}-\d{2}-\d{2}',text):
            return date.fromisoformat(text)
        m = re.fullmatch(rf'({_MONTH})\s+(\d{{1,2}})(?:,?\s+(\d{{4}}))?',text,re.I)
        if m:
            year = int(m[3]) if m[3] else default_year
            if year is not None:
                return date(year,MONTHS[m[1].lower()],int(m[2]))
    except ValueError:
        return None
    return None


def explicit_range(text):
    """Two stated dates; a trailing year may cover both dates. Never infer a year from today's date."""
    m = re.fullmatch(rf'({_DATE})\s*(?:to|through|until|[–—])\s*({_DATE})',text.strip(),re.I)
    if not m:
        m = re.fullmatch(rf'({_MONTH})\s+(\d{{1,2}})\s*[-–—]\s*(\d{{1,2}}),?\s+(\d{{4}})',text.strip(),re.I)
        if m:
            a,b = explicit_date(f'{m[1]} {m[2]} {m[4]}'),explicit_date(f'{m[1]} {m[3]} {m[4]}')
            return (a,b) if a and b and a<=b else None
        return None
    a,b = explicit_date(m[1]),explicit_date(m[2])
    if a is None and b is not None:
        a = explicit_date(m[1],b.year)
        if a and a>b and re.search(r'\b(?:december|dec)\b',m[1],re.I):
            a = explicit_date(m[1],b.year-1)
    if b is None and a is not None:
        b = explicit_date(m[2],a.year)
        if b and b<a and re.search(r'\b(?:january|jan)\b',m[2],re.I):
            b = explicit_date(m[2],a.year+1)
    return (a,b) if a and b and a<=b else None


def _date_in_window(text,trip):
    d=explicit_date(text)
    if d:return d
    span=explicit_range(trip.travel_window)
    if span:
        matches=[d for y in range(span[0].year,span[1].year+1) if (d:=explicit_date(text,y)) and span[0]<=d<=span[1]]
        if len(matches)==1:return matches[0]
    return None


def _calendar_add(title,start,end,calendar):
    # Only suppress an identical personal entry, not an unrelated researched event.
    if any(c.get('origin')=='user' and c.get('title','').casefold()==title.casefold() and c.get('start')==str(start) and (c.get('end') or c.get('start'))==str(end) for c in calendar):
        return [],True
    return [CalendarChange(action='add',title=title,start_date=str(start),end_date=str(end))],False


def local_edit(message,trip,calendar):
    text=clean_request(message)
    # Single explicit event, with no external facts or further objectives.
    m=re.fullmatch(rf'(?:please\s+)?(?:add|put|schedule)\s+(?:my\s+)?(.{{1,160}}?)\s+on\s+({_DATE})\s+(?:to|in|on)\s+(?:my|the)\s+calendar',text,re.I)
    if m and not re.search(r'\b(?:and (?:find|search|check|compare|book|add)|you (?:found|researched)|all events|the events)\b|[.!?\n]',m[1],re.I):
        d=_date_in_window(m[2],trip)
        if d is None:
            return TravelOutput(reply='Please provide a valid calendar date including the year.')
        title=m[1].strip()
        if title.casefold().startswith(('this ','that ')) or title.casefold() in ('this','that','it'):
            return None
        # Keep the user's event name; do not invent venue/time.
        changes,exists=_calendar_add(title,d,d,calendar)
        return TravelOutput(reply=f'{title} is already on your calendar for {d}.' if exists else f'Added {title} on {d} to your calendar as your personal plan.',calendar_changes=changes)
    # Explicit preference save: preserve previous preferences and require UI confirmation.
    m=re.fullmatch(r'((?:I|We)\s+(?:prefer|would prefer|would like)\b[^\n]{1,1500}?)\.\s*(?:please\s+)?save\s+(?:this|that|my)\s+preference',text,re.I)
    if m and not re.search(r'\b(?:search|look up|find|compare|book)\b|[?]',m[1],re.I):
        value=m[1].strip().rstrip('.')+'.'
        old=trip.nice_to_have.strip()
        if value.casefold().rstrip('.') in [l.strip().casefold().rstrip('.') for l in old.splitlines()]:
            return TravelOutput(reply='This preference is already saved.')
        combined='\n'.join(x for x in (old,value) if x)
        if len(combined)>6000:return TravelOutput(reply='Your preference field is full. Please edit it in the sidebar; no change was made.')
        return TravelOutput(reply='I prepared a preference update. Select Apply changes to save it alongside your existing preferences.',context_changes=[ContextChange(field='nice_to_have',value=combined)])
    # Explicitly chosen trip dates: propose saved-context change; add a personal trip entry only if requested.
    m=re.fullmatch(r'(?:I|We)\s+(?:have decided|decided)\s+to\s+travel\s+from\s+(.+?)\.\s*(?:please\s+)?update\s+my\s+travel\s+dates(?:\s+and\s+add\s+this\s+trip\s+to\s+my\s+calendar)?',text,re.I)
    if m:
        span=explicit_range(m[1])
        if not span:return TravelOutput(reply='Please provide a valid start and end date, including the year. No dates were changed.')
        start,end=span
        value=f'{start} to {end}'
        changes=[]
        add=bool(re.search(r'add this trip to my calendar$',text,re.I))
        if add:
            title=(f'Trip to {trip.destination}' if trip.destination else trip.trip_name)[:200]
            changes,_=_calendar_add(title,start,end,calendar)
        reply=f'Your proposed travel dates are {start} to {end}. Select Apply changes to save the dates.'
        if add:reply+=' The personal trip entry is included for your calendar.'
        return TravelOutput(reply=reply,context_changes=[ContextChange(field='travel_window',value=value)],calendar_changes=changes)
    # Only explicit, uniquely matched personal entries can be deleted by this fast path.
    m=re.fullmatch(rf'(?:please\s+)?(?:remove|delete)\s+(?:my\s+)?(?:personal\s+)?(.{{1,160}}?)(?:\s+entry)?\s+on\s+({_DATE})\s+from\s+(?:my|the)\s+calendar',text,re.I)
    if m:
        d=_date_in_window(m[2],trip)
        if d is None:return TravelOutput(reply='Please specify a valid date including the year. Nothing was removed.')
        matches=[c for c in calendar if c.get('origin')=='user' and c.get('title','').casefold()==m[1].strip().casefold() and c.get('start')==str(d)]
        if len(matches)==1:return TravelOutput(reply=f'Removed {matches[0]["title"]} on {d} from your calendar.',calendar_changes=[CalendarChange(action='remove',ids=[matches[0]['id']])])
        return TravelOutput(reply='I could not uniquely match that personal calendar entry. Nothing was removed.')
    return None
