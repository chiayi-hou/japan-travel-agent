"""Follow-up questions about earlier results are answered from stored evidence, not by new research.

A question about where a price came from, whether it is live, how a total was calculated or what a tool can do is not a
request to refresh anything. Only an explicit request for new/refreshed information starts research."""
import json
import os
import re

_REF = re.compile(r"\b(?:option|plan)\s+[a-e]\b|\bthe\s+(?:option|plan)s?\b|\bthat\s+(?:option|plan|price|total|number)|\bthose\s+(?:prices|results|options|flights|hotels|numbers)|\byou\s+(?:gave|showed|suggested|recommended|found|quoted|mentioned|displayed|listed)|\byour\s+(?:estimate|recommendation|options?|price|prices|numbers|calculation|total)|\b(?:earlier|previous(?:ly)?|above)\b|\bdisplayed\s+price|\bthis\s+(?:price|total)|上面|剛剛|刚刚|你給|你给|之前", re.I)
_ASK = re.compile(r"real[- ]?time|\blive\b|estimat|\bactual\b|displayed|how\s+(?:did|do|was|is)\s+(?:you|that|this|it|the)|where\s+(?:did|does|is).{0,40}(?:come|get|from)|\bsource\b|why\s+(?:is|did|was|does)|\bexplain\b|\bmock\b|verified|accurate|are\s+you\s+sure|\bconfirm|includ(?:e|es|ed)\b|are\s+you\s+able|can\s+you\s+(?:actually\s+)?(?:get|check|retrieve)|up[- ]to[- ]date|stale|cache|when\s+was|真的|即時|即时|估計|估计|實際|实际", re.I)
_PROVENANCE = re.compile(r"where\s+(?:did|does|is).{0,40}(?:come|get|from)|real[- ]?time|\blive\b|estimat|displayed|\bactual\b|how\s+(?:did|do|was|is)\s+(?:you|that|this|it|the).{0,30}(?:calculat|get|know|price|total)|\bsource\b|\bmock\b|cache|up[- ]to[- ]date|stale|accurate|when\s+was|真的|即時|即时|估計|估计|實際|实际", re.I)
_REFRESH = re.compile(r"\brefresh\b|\bre-?check\b|\bre-search\b|\b(?:re)?search\s+again\b|look\s+(?:it\s+)?up\s+again|check\s+again|update\s+(?:the\s+)?(?:price|quote|option)|\blatest\b|fetch|get\s+me\s+(?:new|fresh|current)|(?:new|fresh|current)\s+(?:price|quote|flight|option|hotel)s?|find\s+(?:me\s+)?(?:more|other|new|alternative)|try\s+(?:another|other)|other\s+(?:dates|options|hotels|flights)|重新(?:查|搜尋|搜索|確認|驗證)|再查|更新|刷新", re.I)



# A retry of synthesis is not a new research request. Handle this before the other routers.
_NO_NEW_SEARCH = re.compile(
    r"\b(?:no new (?:searches?|research|tool calls?)|without (?:new )?(?:searching|researching|calling (?:any )?(?:external )?tools)|"
    r"(?:do not|don't|never)\s+(?:perform|run|make|start|conduct)\s+(?:any\s+)?(?:new\s+)?(?:searches?|research|tool calls?)|"
    r"(?:do not|don't)\s+(?:search again|call (?:any )?(?:external )?tools)|"
    r"(?:use|reuse)\s+only\s+(?:the\s+)?(?:existing|saved|previous|already collected)\b)|"
    r"不(?:要|用|必)(?:再|重新)?(?:查|搜尋|搜索|呼叫工具)|不要新的搜尋|只用(?:剛剛|先前|之前|已有|現有)", re.I)
_RETRY_WRITER = re.compile(
    r"\b(?:retry|rerun|re-run|restart|regenerate|resume)\b.{0,45}\b(?:writer|synthesis|response|answer|summari[sz]ation|generating|output)\b|"
    r"\b(?:writer|synthesis)\b.{0,45}\b(?:retry|again|timeout|timed out|failed)\b|"
    r"\b(?:retry|regenerate)\s+(?:the\s+)?(?:previous|last)\s+(?:request|response|answer)\b|"
    r"重新(?:寫|整理|生成|輸出|產生)|重試(?:writer|回覆|回答|整理)|再(?:寫|整理|生成|輸出)一次", re.I)
_RECAP_RESEARCH = re.compile(r"\b(?:summari[sz]e|recap|synthesi[sz]e|display|show|write|present)\b.{0,100}(?:research findings|previous attempt|last attempt|previous research|saved research|research results)|(?:整理|總結|寫出|顯示).{0,40}(?:剛剛|之前|先前|已查).{0,20}(?:結果|資料|資訊)", re.I)

def requests_no_search(message):
    return bool(_NO_NEW_SEARCH.search(message or ''))

def is_retry_synthesis(message, pending=False):
    text = (message or '').strip()
    # "Do not search again" is a prohibition, not a request to refresh.
    if _REFRESH.search(_NO_NEW_SEARCH.sub('', text)) and not requests_no_search(text):
        return False
    if _RETRY_WRITER.search(text) or _RECAP_RESEARCH.search(text):
        return True
    return bool(pending and re.fullmatch(r"(?:please\s+)?(?:retry|try again|retry please|再試一次|重試|再來一次)[.!?。！？]*", text, re.I))

_HISTORY_REF = re.compile(r"\b(?:those|these|same|earlier|previous|above|again|instead|former|latter|what about|how about|as before|you (?:found|said|suggested|recommended)|(?:that|this) (?:one|option|hotel|date|price|period|difference|result|plan|trip|flight|number|information)|(?:add|put|save|change) (?:this|that|it)|is it|was it|does it)\b|剛剛|刚刚|之前|上面|那個|這個|這些|那些|改成|一樣|一样", re.I)

def needs_history(message):
    return bool(_HISTORY_REF.search(message or ''))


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
    if requests_no_search(text) or is_retry_synthesis(text) or is_plan_entry(text):
        return False
    if not _DOMAIN.search(text) or not _RESEARCH_ASK.search(text):
        return False
    # Pure preference/summary/context-update requests stay tool-free, unless they also ask for new data.
    if _NO_RESEARCH.search(text) and not re.search(r'\b(?:find|search|compare|check|look\s*up|refresh|re-?check|latest)\b', text, re.I):
        return False
    return True


# A statement of plans/preferences or explicit saved-state edit is user data, not research.
_PLAN_ENTRY = re.compile(
    r"\b(?:i|we)(?:'m| am| are)?\s+(?:plan(?:ning)?|going|want|would like|wish|hope)\s+to\s+(?:go|visit|see|stop|stay|check out|eat|try)\b"
    r"|\b(?:i|we)(?:'ve| have)?\s+(?:booked|decided)\b|\b(?:i|we)\s+(?:prefer|must|have to|need to be|would rather)\b"
    r"|\b(?:add|put|schedule|save|include|insert|delete|remove|clear|erase|update|change|set|replace|record)\b.{0,100}\b(?:plans?|itinerary|calendar|schedule|travel (?:window|period|dates)|trip dates|must follow|nice to have|preferences|destination|origin|travelers|confirmed bookings|existing plans)\b"
    r"|我(?:要|想|打算|計畫|计划|預計)去|我(?:比較喜歡|偏好|必須|一定要|已經訂|已訂)|(?:加|放|新增|寫|写)(?:到|入|進)(?:我的)?(?:行程|行事曆|日曆|日历|計畫|计划)|(?:行程|行事曆|日曆).{0,6}(?:刪除|删除|移除)|(?:修改|更改|設定|更新).{0,30}(?:旅行日期|旅遊日期|行程|偏好|目的地)|行きたい|予定に(?:追加|入れ)", re.I)
# Only actual requests for new facts veto an edit. Polite "could you add ...?" and
# nouns such as hotel/flight are not, by themselves, research requests.
_RESEARCH_REQUEST = re.compile(
    r"\b(?:find|search|look\s*up|compare|recommend|suggest|verify|refresh|re-?check)\b"
    r"|\bcheck\s+(?:if|whether|availability|prices?|rates?|opening hours|the (?:price|schedule|weather))\b"
    r"|\b(?:what|which|when|where|how much|how long|how do|how can|is there|are there)\b"
    r"|\b(?:is|are)\s+(?:it|they|the .{0,40})\s*(?:open|available|expensive|cheap|crowded)\b"
    r"|\b(?:can|could|would)\s+you\s+(?:tell|check|get|retrieve)\b"
    r"|(?:幫我查|幫我找|查一下|找一下|搜尋|搜索|比較|比较|推薦|推荐|有沒有|多少錢|幾點|能不能查|是否有|是否營業|調べ|探し|教えて)", re.I)

def is_plan_entry(message):
    text = message or ''
    return bool(_PLAN_ENTRY.search(text)) and not bool(_RESEARCH_REQUEST.search(text))


def calendar_edit_requested(message):
    """Include calendar IDs only for actual edits, not a bus or railway schedule inquiry."""
    text = message or ''
    return bool(re.search(r"\b(?:add|put|schedule|save|include|insert|delete|remove|clear|erase|update|change|set|replace|record)\b.{0,100}\b(?:plans?|itinerary|calendar|schedule)\b|(?:add|remove|delete|clear)\b.{0,50}\b(?:event|reminder)\b|(?:加|放|新增|寫|写|刪除|移除|修改).{0,25}(?:行事曆|日曆|行程)|予定に(?:追加|入れ)", text, re.I))


def research_response_mode(message, findings, has_candidates=False):
    """Choose the Writer workload from the request, not merely the presence of Booking."""
    m = message or ''
    booking = any(f.get('specialty') == 'booking' and f.get('status') == 'completed' for f in findings or [])
    flights = bool(re.search(r'\b(?:flights?|airfare|airline|fares?)\b|機票|航班', m, re.I))
    hotels = bool(re.search(r'\b(?:hotels?|accommodations?|lodging)\b|飯店|住宿|酒店', m, re.I))
    full_plan = bool(re.search(r'\b(?:travel|trip)\s+(?:options|plans|alternatives)\b|\b(?:plan|compare|recommend|design|build)\b.{0,45}\b(?:trip|itinerary|date pairs|travel dates)\b|比較.{0,20}(?:行程|旅遊方案)|規劃.{0,20}(?:旅行|行程)', m, re.I))
    if booking and (has_candidates or full_plan or (flights and hotels)):
        return 'options'
    transport = bool(re.search(r'airport.{0,60}bus|bus.{0,60}airport|limousine|\b(?:railway|train|transit|shuttle)\b|機場巴士|機場接駁|直達巴士|電車', m, re.I))
    comparisons = bool(re.search(r'\b(?:compare|historical|historically|trends?|generally|typically|seasonal|different periods|cheaper|cheapest|more expensive)\b|比較|歷史|歷年|往年|趨勢', m, re.I))
    if transport and not comparisons and not full_plan:
        return 'simple'
    if hotels and not comparisons and not full_plan and not flights:
        return 'simple'
    return 'analysis'
