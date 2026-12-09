"""Shared routing vocabulary for prompts, delegation and actual source calls.
Only constrain clear objectives; ambiguous/mixed requests keep the normal Lead flow.
"""
import re

SQL_TOOLS = frozenset(('read_mappings','get_enum_values','run_sql','compare_monthly_accommodation'))
BOOKING_TOOLS = frozenset(('search_flights','search_flight_calendar','search_japan_hotels'))
# Remove explicit prohibitions from objective detection, not from the actual task text.
_NEGATIVE = re.compile(r'\b(?:do not|don\'t|never|without)\s+(?:search(?:\s+for)?|look\s+up|call|retrieve|request|use|check|compare|perform)\b[^.!?;\n]*', re.I)
_SQL_MARKER = re.compile(r'\bsql[- ]only\b|\b(?:local|historical)\s+(?:holiday\s+|travel\s+|statistics\s+|accommodation\s+)?(?:database|data)\s+only\b|\b(?:use|query)\s+only\s+(?:the\s+)?(?:local\s+)?(?:database|sql)\b|\b(?:local\s+holiday\s+database|hotel_price_index|relative_price_index|accommodation_monthly|accommodation_statistics|public_holidays|read_mappings|run_sql|compare_monthly_accommodation)\b|僅用.*資料庫|只用.*資料庫', re.I)
_STATS = re.compile(r'\b(?:occupancy|guest nights?|bed utilization|tourism demand|accommodation statistics|public holidays?|holiday database|price ind(?:ex|ices)|cpi|crowds?|crowding|tourist periods?)\b|住宿率|住房率|國定假日|觀光人潮|歷史房價', re.I)
_HISTORY = re.compile(r'\b(?:historical(?:ly)?|seasonal(?:ity)?|typical(?:ly)?|previous years|past years|long[- ]term|historical data|historical statistics)\b|歷史|歷年|往年', re.I)
_HOTEL_PRICE = re.compile(r'\b(?:hotel|accommodation|lodging|room)\s+(?:prices?|rates?|costs?)\b|房價|住宿費', re.I)
_WEATHER = re.compile(r'\b(?:weather|temperature|precipitation|rainfall|forecast)\b|天氣|降雨', re.I)
_TRANSPORT = re.compile(r'\b(?:airport\s+(?:limousine|bus|transfer|access)|limousine\s+bus|bus\s+(?:stop|terminal|schedule|timetable|service|access)|railway|train\s+(?:schedule|route|timetable)|transit|shuttle|direct bus)\b|機場巴士|機場接駁', re.I)
_ACTIVITY = re.compile(r'\b(?:anime|collab|pop[- ]?up|vtuber|events?|exhibition)\b|活動|コラボ',re.I)
_FLIGHT = re.compile(r'\b(?:flights?|airfares?|airlines?|round[- ]?trip|one[- ]way|nonstop)\b|機票|航班',re.I)
_LIVE_PRICE = re.compile(r'\b(?:live|current|actual|real[- ]time|date[- ]specific)\s+(?:[\w-]+\s+){0,2}(?:prices?|rates?|quotes?|availability|flights?|hotels?)\b|\b(?:room availability|available rooms?|flight schedules?|price quotes?|booking options?)\b|即時房價|空房',re.I)
_BOOKING_VERB = re.compile(r'\b(?:find|search|retrieve|compare|check|list|show|get|look up|recommend)\b',re.I)
_NO_PAID = re.compile(r'\b(?:do not|don\'t|never|without)\s+(?:search(?:\s+for)?|look up|call|retrieve|request|check|compare|use)\b[^.!?;\n]*(?:\b(?:live\s+)?(?:flights?|hotels?|room rates?|hotel prices?|booking|serpapi|apify)\b)|\bno\s+(?:live\s+)?(?:flight or hotel|hotel or flight|hotel price|flight price|booking)\s+(?:search|quotes?|research)|不要.*(?:機票|飯店|酒店|房價)',re.I)


def positive_text(text):
    return _NEGATIVE.sub('',text or '')


def sql_only_task(text):
    s=positive_text(text)
    if _WEATHER.search(s) or _TRANSPORT.search(s) or _ACTIVITY.search(s) or _LIVE_PRICE.search(s) or _FLIGHT.search(s):
        return False
    return bool(_SQL_MARKER.search(s) or _STATS.search(s) or (_HISTORY.search(s) and _HOTEL_PRICE.search(s)))


def request_scope(text):
    """A clear SQL question cannot trigger a live booking even if Lead misreads context."""
    s=positive_text(text)
    if sql_only_task(s):
        return 'sql_only'
    if _NO_PAID.search(text or ''):
        return 'no_booking'
    if (_STATS.search(s) or _WEATHER.search(s) or _TRANSPORT.search(s)) and not (_FLIGHT.search(s) or _LIVE_PRICE.search(s) or (_HOTEL_PRICE.search(s) and not _HISTORY.search(s))):
        return 'no_booking'
    return 'any'


def scope_allows_tool(scope, tool):
    if scope=='sql_only':return tool in SQL_TOOLS
    if scope=='no_booking':return tool not in BOOKING_TOOLS
    return True
