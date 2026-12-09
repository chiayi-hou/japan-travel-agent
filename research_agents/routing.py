"""Programmatic delegation rules. These do not depend on the Lead following its prompt.

Event discovery (anime/game/character/franchise collaborations, cafes, pop-ups,
exhibitions) belongs only to Activity, whose only discovery source is Collabo Cafe.
Activity has no Google Search tool, and tasks that ask for Google/identity lookups
or that hand event discovery to another specialty are rejected before any agent runs.
"""
import re
from runtime.research_scope import sql_only_task, positive_text

# Asking Activity (or anyone) to run web/Google lookups to work out what a keyword is.
_WEB_LOOKUP = re.compile(
    r'google|ググ|web\s*search|search\s+the\s+(?:web|internet)|search_web|ウェブ検索|ネット検索'
    r'|identify\s+what|what\s+(?:this|the)\s+(?:word|term|keyword)|what\s+it\s+(?:stands|means)'
    r'|stands\s+for|identity\s+(?:lookup|search)|slang|shorthand',
    re.I)

# Franchise / collaboration event discovery vocabulary.
_EVENT_DISCOVERY = re.compile(
    r'anime|アニメ|manga|マンガ|漫画|collab|コラボ|pop-?\s?up|ポップアップ|franchise|フランチャイズ'
    r'|character|キャラ|vtuber|cafe|café|カフェ|exhibition|展示|原画展|merch|グッズ'
    r'|(?:announced|upcoming|ongoing)\s+(?:\S+\s+)?events',
    re.I)


def validate_task(specialty, task, keyword=''):
    """Return an error string if the delegation is not allowed, else None."""
    text = f'{task} {keyword}'
    if specialty == 'activity':
        if _WEB_LOOKUP.search(task):
            return ('Activity has no Google Search. Event discovery uses Collabo Cafe only, searching the '
                    'user\'s exact keyword; do not ask for identity or meaning lookups. Ask the user for the '
                    'full Japanese title or a Collabo Cafe URL if no matches are found.')
        return None
    if _EVENT_DISCOVERY.search(text):
        return ('Anime/game/franchise collaboration, cafe, pop-up and exhibition discovery must be assigned '
                'to the activity specialty (Collabo Cafe). Other specialties cannot research it.')
    return None


# ---- ownership and budget awareness (checked before any researcher is started) ----
_TRANSPORT = re.compile(r'airport\s+(?:limousine|bus|transfer|access)|limousine\s+bus|bus\s+(?:stop|terminal|schedule|timetable|service)|railway|train\s+(?:schedule|route|timetable)|timetable|transit|shuttle', re.I)
_FLIGHTS = re.compile(r'flight|airfare|\bfares?\b|airline|nonstop|round[- ]?trip|one[- ]way|航班|機票|机票|航空', re.I)
_HOTELS = re.compile(r'hotel|accommodation|lodging|ホテル|飯店|酒店|住宿|check[- ]?in', re.I)
_FREE_CONDITIONS = re.compile(r'weather|forecast|temperature|rain|historical|holiday|crowd|tourism|天氣|天气|気象', re.I)


def validate_ownership(specialty, task, keyword=''):
    """Historical SQL and transport belong to Conditions; live quotes belong to Booking."""
    if sql_only_task(task):
        return None if specialty == 'conditions' else 'Historical statistical and local SQL tasks belong to the conditions specialty, not booking or activity.'
    text = positive_text(task)
    price = re.search(r'price|rate|cost|quote|check[- ]?in|料金|價|价', text, re.I)
    if specialty == 'booking' and _TRANSPORT.search(text) and not (_FLIGHTS.search(text) or (_HOTELS.search(text) and price)):
        return 'Transportation (airport buses, railways, timetables) is owned by the conditions specialty. Reuse its findings or assign it there.'
    if specialty in ('conditions', 'activity') and (_FLIGHTS.search(text) or (_HOTELS.search(text) and re.search(r'price|rate|cost|quote|料金|價|价', text, re.I))):
        return 'Live flight and hotel prices are owned by the booking specialty; separate historical and transport tasks.'
    return None


def validate_budget(remaining, specialty, task, keyword=''):
    """remaining: ResearchState.remaining(). Returns (error, note): reject a task whose only needed tools are exhausted;
    keep a mixed task but tell the researcher what is unavailable."""
    if specialty == 'activity':
        return ('Collabo Cafe search budget for this request is exhausted; Activity has no other source.' if remaining['collabo'] <= 0 else None), ''
    if specialty == 'conditions':
        if sql_only_task(task): return None, ''
        if remaining['web'] <= 0 and not _FREE_CONDITIONS.search(task):
            return 'Google Search budget for this request is exhausted and the task needs no weather/holiday tools.', ''
        return None, ('Google Search is exhausted: do not call search_web.' if remaining['web'] <= 0 else '')
    flights, hotels = bool(_FLIGHTS.search(task)), bool(_HOTELS.search(task))
    flights_dead = remaining['flight_calendar'] <= 0 and remaining['flight_detail'] <= 0
    hotels_dead = remaining['hotel'] <= 0
    need_dead = ([flights_dead] if flights else []) + ([hotels_dead] if hotels else [])
    if need_dead and all(need_dead):
        return 'The flight/hotel searches this task needs are exhausted for this request; summarize existing evidence instead.', ''
    notes = []
    if flights and flights_dead: notes.append('flight searches are exhausted')
    if hotels and hotels_dead: notes.append('hotel searches are exhausted')
    if flights and not flights_dead:
        if remaining['flight_calendar'] <= 0: notes.append('flight calendar is exhausted')
        if remaining['flight_detail'] <= 0: notes.append('detailed flight search is exhausted')
    return None, ('Unavailable: ' + '; '.join(notes) + '. Do not call those tools; report the gap.') if notes else ''


def validate_followup(state, tasks, gap):
    """Second research round policy. All must hold: a specific gap, a usable tool with budget (checked per task),
    and a reasonable chance of new evidence. Returns an error string or None."""
    if state.rounds < 1:
        return None
    if not (gap or '').strip() or len(gap.strip()) < 12:
        return 'A further round needs unresolved_gap: the specific missing information that materially affects the decision. If none, output DONE.'
    prev = [f for f in state.findings if f.get('status') in ('completed', 'failed')]
    if prev and not any(f.get('further_research', 'unknown') in ('useful', 'unknown') for f in prev):
        return 'The previous round reported that further research is not useful or is blocked. Stop and synthesize.'
    return None
