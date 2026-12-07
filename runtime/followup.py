"""Follow-up questions about earlier results are answered from stored evidence, not by new research.

A question about where a price came from, whether it is live, how a total was calculated or what a tool can do is not a
request to refresh anything. Only an explicit request for new/refreshed information starts research."""
import json
import os
import re

_REF = re.compile(r"\b(?:option|plan)\s+[a-e]\b|\bthe\s+(?:option|plan)s?\b|\bthat\s+(?:option|plan|price|total|number)|\bthose\s+(?:prices|results|options|flights|hotels|numbers)|\byou\s+(?:gave|showed|suggested|recommended|found|quoted|mentioned|displayed|listed)|\byour\s+(?:estimate|recommendation|options?|price|prices|numbers|calculation|total)|\b(?:earlier|previous(?:ly)?|above)\b|\bdisplayed\s+price|\bthis\s+(?:price|total)|上面|剛剛|刚刚|你給|你给|之前", re.I)
_ASK = re.compile(r"real[- ]?time|\blive\b|estimat|\bactual\b|displayed|how\s+(?:did|do|was|is)\s+(?:you|that|this|it|the)|where\s+(?:did|does|is).{0,40}(?:come|get|from)|\bsource\b|why\s+(?:is|did|was|does)|\bexplain\b|\bmock\b|verified|accurate|are\s+you\s+sure|\bconfirm|includ(?:e|es|ed)\b|are\s+you\s+able|can\s+you\s+(?:actually\s+)?(?:get|check|retrieve)|up[- ]to[- ]date|stale|cache|when\s+was|真的|即時|即时|估計|估计|實際|实际", re.I)
_PROVENANCE = re.compile(r"where\s+(?:did|does|is).{0,40}(?:come|get|from)|real[- ]?time|\blive\b|estimat|displayed|\bactual\b|how\s+(?:did|do|was|is)\s+(?:you|that|this|it|the).{0,30}(?:calculat|get|know|price|total)|\bsource\b|\bmock\b|cache|up[- ]to[- ]date|stale|accurate|when\s+was|真的|即時|即时|估計|估计|實際|实际", re.I)
_REFRESH = re.compile(r"refresh|re-?check|re-?search|search\s+again|look\s+(?:it\s+)?up\s+again|check\s+again|update\s+(?:the\s+)?(?:price|quote|option)|\blatest\b|fetch|get\s+me\s+(?:new|fresh|current)|(?:new|fresh|current)\s+(?:price|quote|flight|option|hotel)s?|find\s+(?:me\s+)?(?:more|other|new|alternative)|try\s+(?:another|other)|other\s+(?:dates|options|hotels|flights)|重新|再查|更新|刷新", re.I)


_DISPLAY_TARGET = re.compile(r"calendar|workspace|event(?:s| list)?|flight(?:s| results)?|hotel(?:s| prices)?|行事曆|日曆|活动|活動|機票|飯店|酒店", re.I)
_DISPLAY_CUE = re.compile(r"(?:did not|didn't|cannot|can't|could not|couldn't|don't|do not)\s+(?:see|find)|not (?:showing|displayed|visible)|(?:missing|disappeared).{0,40}(?:calendar|workspace)|(?:calendar|workspace).{0,50}(?:missing|blank|empty|not showing)|(?:show|display|list|restore|put|add).{0,80}(?:already (?:found|retrieved|searched)|(?:you|we) (?:already )?(?:found|retrieved|searched)|those|previous|earlier|again)|(?:看不到|沒看到|没有看到|沒有顯示|没显示|不見了|没显示出来)|(?:顯示|显示|列出|放回).{0,40}(?:剛剛|之前|先前|已經|已查)", re.I)

def is_presentation_request(message):
    m = message or ''
    if re.search(r'(?:cannot|can\'t|could not|couldn\'t)\s+find', m, re.I) and not re.search(r'calendar|workspace|previous|earlier|already|you (?:found|showed)|行事曆|日曆|剛剛|之前', m, re.I):
        return False
    return bool(_DISPLAY_TARGET.search(m) and _DISPLAY_CUE.search(m)) and not bool(_REFRESH.search(m) or re.search(r"\b(?:search|look up|find new|verify latest|delete|remove|clear)\b|重新查|刪除|移除", m, re.I))


def is_followup(message):
    """About earlier results/capabilities, and not a request for new or refreshed information."""
    m = message or ''
    return len(m) < 500 and bool(_REF.search(m)) and bool(_ASK.search(m)) and not _REFRESH.search(m)


def is_capability_question(message):
    m = message or ''
    return bool(re.search(r"are\s+you\s+able|can\s+you\s+(?:actually\s+)?(?:get|check|retrieve)|do\s+you\s+(?:have|use)\s+(?:live|real)", m, re.I)) and not _REFRESH.search(m)


def _mode_note():
    f, h = os.getenv('FLIGHT_MODE', 'mock').lower(), os.getenv('HOTEL_MODE', 'mock').lower()
    parts = []
    parts.append('Flight prices come from Google Flights via SerpApi' + (' (live mode)' if f == 'live' else ' (currently MOCK mode: synthetic test prices, not real fares)'))
    parts.append('hotel prices come from Jalan via Apify' + (' (live mode)' if h == 'live' else ' (currently MOCK mode: only one offline fixture, no real quotes)'))
    return '; '.join(parts) + '. A live search is rate-limited by per-request and provider budgets.'


def _stamp(r):
    mode = 'mock test data' if r.get('mode') == 'mock' else ('live' + (', served from this app\'s cache' if r.get('cache_hit') else ''))
    return f"{mode}, retrieved {r.get('retrieved_at') or 'at an unknown time'}"


def provenance_answer(message, evidence):
    """Deterministic answer about price provenance from stored evidence: no LLM, no tools, no refresh."""
    ev = evidence or {}
    options = ev.get('options') or []
    m = re.search(r"\b(?:option|plan)\s+([a-e])\b", message or '', re.I)
    idx = ord(m.group(1).upper()) - 65 if m else None
    opt = options[idx] if idx is not None and 0 <= idx < len(options) else (options[0] if len(options) == 1 else None)
    lines = []
    if opt is None:
        lines.append("I don't have a stored option to inspect for that, so I am not guessing about its prices." if m or options else "I have no earlier price results in this session.")
        if not is_capability_question(message) and not options:
            pass
    else:
        cs = opt.get('cost_summary') or {}
        ref = cs.get('reference') or {}
        fl = (ref.get('flights') or {})
        rq, fp = fl.get('reference_quotes'), fl.get('final_pair_quotes')
        label = f"Option {chr(65 + options.index(opt))}"
        if fp:
            lines.append(f"{label}: the flight figure is a total for a selected outbound and return pair: {fp['min']:,.0f}–{fp['max']:,.0f} {fp['currency']} ({_stamp(fp)}).")
        elif rq:
            lines.append(f"{label}: the flight figures ({rq['min']:,.0f}–{rq['max']:,.0f} {rq['currency']}, {rq['count']} quotes) are retrieved round-trip reference quotes for the outbound choice ({_stamp(rq)}). The return flight was not finalized, so they are not final fares or one-way prices.")
        else:
            lines.append(f"{label}: no flight price was retrieved for it.")
        comps = cs.get('components') or []
        est = [c['label'] for c in comps if c.get('status') == 'estimated']
        miss = cs.get('missing') or []
        hotel_priced = any(h.get('priced') for h in (ref.get('hotels') or []))
        lines.append('Accommodation: ' + ('retrieved hotel prices exist but their basis (night/person/room/stay) is not stated by the source.' if hotel_priced else 'no hotel price was retrieved.'))
        if cs.get('estimated_total'):
            t = cs['estimated_total']; lines.append(f"The total {t['amount']:,.0f} {t['currency']} is {'an estimate' if t.get('estimated') else 'a sum of verified prices'}" + (f" (estimated parts: {', '.join(est)})." if est else '.'))
        else:
            lines.append('The total is incomplete' + (f" (missing: {'; '.join(miss[:4])})." if miss else '.'))
    lines.append('I did not run any search to answer this. ' + _mode_note() + ' Ask me to refresh the prices if you want a new search.')
    return ' '.join(lines)


def compact_evidence_text(evidence, limit=3500):
    """Stored evidence in a compact form for the Writer (original retrieval times preserved, raw payloads never replayed)."""
    ev = evidence or {}
    out = []
    for i, o in enumerate(ev.get('options') or []):
        cs = o.get('cost_summary') or {}
        out.append(f"Option {chr(65 + i)} '{o.get('title')}' {o.get('departure_date')}->{o.get('return_date')}; known subtotals {json.dumps(cs.get('known_subtotals') or {})}; total {'incomplete' if not cs.get('estimated_total') else cs['estimated_total']}; missing {cs.get('missing')}; reference {json.dumps((cs.get('reference') or {}).get('flights', {}).get('reference_quotes') or {}, ensure_ascii=False)}")
    for f in (ev.get('flights') or [])[:20]:
        out.append(f"Flight {f.get('airline')} {','.join(f.get('flight_numbers') or [])} {f.get('from')}->{f.get('to')} {f.get('departs')}-{f.get('arrives')} {'nonstop' if f.get('nonstop') else 'connecting'} {f.get('price')} {f.get('currency')} [{f.get('stage')}, out {f.get('outbound_date')} ret {f.get('return_date')}, {f.get('mode')}, retrieved {f.get('retrieved_at')}]")
    for h in (ev.get('hotels') or [])[:10]:
        out.append(f"Hotel {h.get('name')} ({h.get('area')}) {h.get('check_in')}->{h.get('check_out')} {h.get('price')} {h.get('currency')} basis unknown [{h.get('mode')}, retrieved {h.get('retrieved_at')}] {h.get('url')}")
    return ('\n'.join(out))[:limit]


# Initial-turn intent classification (formerly research_gate.py)
_DOMAIN = re.compile(
    r'flight|fare|airfare|airline|航班|机票|航空|フライト|hotel|ホテル|酒店|accommodat|weather|rain|temperature|forecast|天気|天气'
    r'|holiday|holidays|祝日|airport|bus\b|railway|train|shinkansen|transit|route|空港|バス|電車'
    r'|event|events|festival|fireworks|collab|cafe|café|pop-?up|exhibition|anime|イベント|コラボ|カフェ|展'
    r'|occupancy|accommodation statistic|crowd|price|prices|cost of|how much|seasonal',
    re.I)
_RESEARCH_ASK = re.compile(r'\b(?:find|search|look\s*up|compare|check|show|list|recommend|suggest|what|which|when|where|how|is there|are there|any|do you know|tell me|refresh|re-?check|re-?search|latest)\b'
                  r'|[?？]|找|查|比较|比較|探して|調べ|教えて', re.I)
_NO_RESEARCH = re.compile(r'\b(?:summari[sz]e|recap|remind me|my (?:current )?(?:preferences|priorities|plans?|bookings?|trip))\b'
                          r'|(?:update|change|add|remove|save|set)\s+(?:my|the)\b|\bi(?:\'ve| have)?\s+(?:booked|decided)\b|\b(?:add|put|schedule|delete|remove|clear|erase)\b.{0,60}\b(?:calendar|reminder)\b|加到.{0,6}行事曆|刪除|删除|移除|新增.{0,10}(?:行程|活動|行事曆)|\b(?:hi|hello|hey|thanks|thank you)\b', re.I)

def needs_research(message):
    text = message or ''
    if not _DOMAIN.search(text) or not _RESEARCH_ASK.search(text):
        return False
    # Pure preference/summary/context-update requests stay tool-free, unless they also ask for new data.
    if _NO_RESEARCH.search(text) and not re.search(r'\b(?:find|search|compare|check|look\s*up|refresh|re-?check|latest)\b', text, re.I):
        return False
    return True


# A user stating their own plans, or asking to add/remove calendar entries, is user data, not a research request.
# Such messages skip the Lead entirely and go straight to the Writer.
_PLAN_ENTRY = re.compile(
    r"\b(?:i|we)(?:'m| am| are)?\s+(?:plan(?:ning)?|going|want|would like|wish|hope)\s+to\s+(?:go|visit|see|stop|stay|check out|eat|try)\b"
    r"|\b(?:add|put|schedule|save|include|insert|delete|remove|clear|erase)\b.{0,80}\b(?:plan|plans|itinerary|calendar|schedule)\b"
    r"|我(?:要|想|打算|計畫|计划|預計)去|(?:加|放|新增|寫|写)(?:到|入|進)(?:我的)?(?:行程|行事曆|日曆|日历|計畫|计划)|(?:行程|行事曆|日曆).{0,6}(?:刪除|删除|移除)|行きたい|予定に(?:追加|入れ)", re.I)
_RESEARCH_REQUEST = re.compile(
    r"\b(?:find|search|look\s*up|compare|check|recommend|suggest|what|which|when|where|how|is there|are there|any|opening hours|hours|price|prices|cost|weather|forecast|flights?|hotels?|reserv\w*|tickets?|crowd\w*)\b"
    r"|[?？]|找|查|比較|比较|推薦|推荐|調べ|探し|教えて|營業|营业|開放|票價|票价", re.I)

def is_plan_entry(message):
    text = message or ''
    return bool(_PLAN_ENTRY.search(text)) and not _RESEARCH_REQUEST.search(text)
