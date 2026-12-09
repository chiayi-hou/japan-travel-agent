"""Per-request coordination. No cross-user research state or tool results."""
import asyncio
import json
import os
import re
from dataclasses import dataclass, field
from typing import Callable
from travel_context import TravelContext
from runtime.research_scope import scope_allows_tool

MAX_ROUNDS = 2
MAX_TASKS = 6
MAX_CONCURRENT = 3
# Per-answer tool-call limits (all agents, counted when the model requests a source tool; env-adjustable).
# Researcher max_turns follows the skincare agent (14); Lead max_turns is LEAD_TURNS in pipeline.py (12).
MAX_TOOL_CALLS = int(os.getenv('TRAVEL_MAX_TOOL_CALLS', '30'))
MAX_TOOL_CALLS_PER_RESEARCHER = int(os.getenv('TRAVEL_MAX_TOOL_CALLS_PER_RESEARCHER', '10'))
RESEARCHER_TURNS = 14
LIMIT_MESSAGE = 'Tool-call limit for this answer reached. Do not call more tools; summarize the evidence already gathered and state what remains unverified.'
# Flight budget is allocated, not just capped: a calendar quote covers up to 62 days per call, so it gets its own
# pool; detailed searches are spent in (outbound, return) pairs so no round trip is left without its return leg.
PAID_LIMITS = {'search_japan_hotels': int(os.getenv('TRAVEL_HOTEL_LIMIT', '4')),
               'search_flights': int(os.getenv('TRAVEL_FLIGHT_DETAIL_LIMIT', '4')),
               'search_flight_calendar': int(os.getenv('TRAVEL_FLIGHT_CALENDAR_LIMIT', '3')),
               'search_web': int(os.getenv('TRAVEL_WEB_LIMIT', '5'))}

COLLABO_LIMIT = int(os.getenv('TRAVEL_COLLABO_LIMIT', '8'))
HOTEL_PER_WINDOW = int(os.getenv('TRAVEL_HOTEL_PER_WINDOW', '2'))          # hotel searches allowed for one (check-in, check-out) window, so other segments still get priced
FLIGHT_FAMILIES = {'flight_calendar': 'search_flight_calendar', 'flight_detail': 'search_flights', 'hotel': 'search_japan_hotels',
                   'web': 'search_web', 'collabo': 'search_collabo_cafe'}
FAMILY_LABEL = {'flight_calendar': 'flight calendar quotes', 'flight_detail': 'detailed flight searches', 'hotel': 'hotel searches',
                'web': 'Google Search', 'collabo': 'Collabo Cafe searches'}

def _tokens(text):
    return set(re.findall(r'[a-z0-9]+|[\u3040-\u30ff\u4e00-\u9fff]', (text or '').lower()))

def similar(a, b, threshold=0.75):
    x, y = _tokens(a), _tokens(b)
    return bool(x and y) and len(x & y) / len(x | y) >= threshold

def budget_blocked(result_text):
    """Distinguish budget exhaustion from provider errors, empty results and unpublished data."""
    try:
        d = json.loads(result_text)
    except (ValueError, TypeError):
        return False
    if not isinstance(d, dict):
        return False
    if d.get('status') == 'budget_exceeded':
        return d.get('reason') != 'reserved_for_return_legs'
    msg = str(d.get('error') or (d.get('message') if d.get('status') == 'error' else '') or '')
    return bool(re.search(r'budget (?:exhausted|reached)', msg, re.I))

@dataclass
class ResearchState:
    trip: TravelContext
    emit: Callable[[dict], None] = lambda event: None
    hooks: object = None
    rounds: int = 0
    tasks: int = 0
    task_keys: set = field(default_factory=set)
    # Researcher findings collected in code (not relayed through the Lead); the Writer's only evidence.
    findings: list = field(default_factory=list)
    event_records: list = field(default_factory=list)
    publish: Callable = lambda record: None
    restore_requested: bool = False
    phase: str = 'routing'
    phase_seconds: dict = field(default_factory=dict)
    tool_jobs: dict = field(default_factory=dict)
    paid_counts: dict = field(default_factory=dict)
    collabo_attempts: int = 0
    tool_calls: int = 0
    calendar: list = field(default_factory=list)   # snapshot of the user's calendar (ids the Writer may reference)
    researcher_calls: dict = field(default_factory=dict)
    # 0 = no routing note; 1 = request needs new data; 2 = Lead already skipped research once
    research_required: int = 0
    research_scope: str = 'any'
    reused_calls: int = 0
    exhausted: set = field(default_factory=set)         # tool names that returned budget_exceeded in this request
    blocked_calls: int = 0                               # calls refused by a runtime limit (no external request made)
    duplicates_avoided: int = 0                          # identical or near-identical searches answered from earlier evidence
    flight_pairs: list = field(default_factory=list)     # distinct round-trip (outbound, return) pairs searched in detail
    hotel_windows: dict = field(default_factory=dict)
    web_queries: list = field(default_factory=list)      # (query, key) of web searches already run
    termination_reason: str = ''
    evidence: dict = field(default_factory=dict)         # compact earlier options/records from the browser
    open_outbounds: dict = field(default_factory=dict)   # round-trip outbound searches still waiting for a return search
    unique_calls: int = 0
    slots: asyncio.Semaphore = field(default_factory=lambda: asyncio.Semaphore(MAX_CONCURRENT))
    # Serialize paid provider calls within this request to avoid redundant in-flight reservations.
    provider_locks: dict = field(default_factory=lambda: {n: asyncio.Lock() for n in ('flight','hotel','web','sql')})

    async def invoke(self, name, original, ctx, raw):
        who = getattr(getattr(ctx,'agent',None),'name','')
        if not scope_allows_tool(self.research_scope, name):
            self.blocked_calls += 1
            return json.dumps({'status':'error','reason':'outside_request_scope','message':'This source is outside the current user request. Use permitted sources only; do not retry.'})
        if self.tool_calls >= MAX_TOOL_CALLS or self.researcher_calls.get(who,0) >= MAX_TOOL_CALLS_PER_RESEARCHER:
            self.blocked_calls += 1
            return json.dumps({'status':'budget_exceeded','reason':'tool_call_limit','message':LIMIT_MESSAGE})
        self.tool_calls += 1
        self.researcher_calls[who] = self.researcher_calls.get(who,0) + 1
        try:
            params = json.loads(raw)
            key = (name, json.dumps(params, sort_keys=True, ensure_ascii=False))
        except (ValueError, TypeError):
            return await original(ctx, raw)
        if key in self.tool_jobs:
            self.reused_calls += 1
            self.duplicates_avoided += 1
            return await asyncio.shield(self.tool_jobs[key])
        if name == 'search_web':
            q = str(params.get('query') or params.get('search_query') or ' '.join(str(v) for v in params.values() if isinstance(v, str)))
            earlier = next((k for text, k in self.web_queries if similar(text, q)), None)
            if earlier is not None:            # another agent already asked essentially this: reuse that evidence
                self.reused_calls += 1; self.duplicates_avoided += 1
                return await asyncio.shield(self.tool_jobs[earlier])
        if name in self.exhausted:
            # Never call an exhausted tool again, with the same or slightly different parameters.
            self.blocked_calls += 1
            return json.dumps({'status':'budget_exceeded','reason':'tool_exhausted_this_request','message':f'{name} already hit its limit in this request. Do not call it again or retry with other parameters; report the gap.'})
        if name == 'search_japan_hotels':
            win = (params.get('check_in'), params.get('check_out'))
            if self.hotel_windows.get(win, 0) >= HOTEL_PER_WINDOW:
                self.blocked_calls += 1
                return json.dumps({'status':'budget_exceeded','reason':'hotel_window_allocation','message':f'Hotel searches for {win[0]} to {win[1]} reached {HOTEL_PER_WINDOW}; remaining hotel budget is kept for other stay windows. Do not compare more properties for this window.'})
        if name == 'search_collabo_cafe':
            if self.collabo_attempts >= COLLABO_LIMIT:
                self.blocked_calls += 1
                self.exhausted.add(name)
                return json.dumps({'status':'budget_exceeded','message':'Collabo Cafe per-request scan limit reached; use current evidence; do not retry or guess.'})
            self.collabo_attempts += 1
        if name == 'search_flights':
            blocked = self.flight_allocation(params)
            if blocked:
                self.blocked_calls += 1
                return json.dumps({'status':'budget_exceeded','reason':'reserved_for_return_legs','message':blocked})
        if name in PAID_LIMITS:
            cap = PAID_LIMITS[name]
            if self.paid_counts.get(name, 0) >= cap:
                self.blocked_calls += 1
                self.exhausted.add(name)
                return json.dumps({'status':'budget_exceeded','message':'Per-request research limit reached; use available evidence. Do not retry.'})
            self.paid_counts[name] = self.paid_counts.get(name, 0) + 1
            if name == 'search_japan_hotels':
                win = (params.get('check_in'), params.get('check_out'))
                self.hotel_windows[win] = self.hotel_windows.get(win, 0) + 1
            if name == 'search_web':
                self.web_queries.append((q, key))
        self.unique_calls += 1
        async def work():
            out = await work_inner()
            if budget_blocked(out):
                self.exhausted.add(name)
            return out
        async def work_inner():
            provider = ('flight' if name.startswith('search_flight') else 'hotel' if name=='search_japan_hotels' else 'web' if name=='search_web' else 'sql' if name in ('run_sql','compare_monthly_accommodation') else None)
            if provider:
                async with self.provider_locks[provider]:
                    return await original(ctx, raw)
            return await original(ctx, raw)
        task = asyncio.create_task(work())
        self.tool_jobs[key] = task
        return await asyncio.shield(task)

    def flight_allocation(self, params):
        """Allocate the flight budget instead of only capping it.
        - A return search (departure_token) always closes its round trip; its pair comes from the original outbound search.
        - A new round-trip outbound search needs budget for its own return call plus every return already owed.
        - After two distinct date pairs, a calendar search must precede further detailed searches.
        Returns an explanation if blocked, else None (and records the search)."""
        from tools import flights
        used = self.paid_counts.get('search_flights', 0)
        remaining = PAID_LIMITS['search_flights'] - used
        token = params.get('departure_token')
        if token:
            orig = flights.TOKEN_SEARCH.get(token)
            pair = (orig['outbound_date'], orig['return_date']) if orig else (params.get('outbound_date'), params.get('return_date'))
            self.open_outbounds.pop(pair, None)
            return None
        if not params.get('return_date'):
            return None
        pair = (params.get('outbound_date'), params.get('return_date'))
        if pair in self.open_outbounds or pair in self.flight_pairs:
            return None
        owed = len(self.open_outbounds)
        if remaining < 2 + owed:
            return (f'Flight detail budget is reserved for return legs of {owed} round trip(s) already started. Do not search another '
                    'outbound; fetch the return options (departure_token) for the shortlisted outbound, or report the limitation.')
        if len(self.flight_pairs) >= 2 and self.paid_counts.get('search_flight_calendar', 0) == 0:
            return ('Additional date pairs need calendar evidence first. '
                    'Use the existing detailed results or shortlist dates using the flight calendar.')
        self.open_outbounds[pair] = True
        self.flight_pairs.append(pair)
        return None

    def stop(self, reason):
        if not self.termination_reason: self.termination_reason = reason

    def remaining(self):
        """Remaining per-request allowances computed from real runtime state (what the Lead is shown)."""
        def left(name, cap): return 0 if name in self.exhausted else max(0, cap - self.paid_counts.get(name, 0))
        return {'flight_calendar': left('search_flight_calendar', PAID_LIMITS['search_flight_calendar']),
                'flight_detail': left('search_flights', PAID_LIMITS['search_flights']),
                'hotel': left('search_japan_hotels', PAID_LIMITS['search_japan_hotels']),
                'web': left('search_web', PAID_LIMITS['search_web']),
                'collabo': 0 if 'search_collabo_cafe' in self.exhausted else max(0, COLLABO_LIMIT - self.collabo_attempts)}

    def budget_report(self):
        r = self.remaining()
        lines = [f"- {FAMILY_LABEL[k]}: {v} left" + (' (EXHAUSTED: do not assign tasks that need it)' if v == 0 else '') for k, v in r.items()]
        lines.append(f"- research rounds left: {max(0, MAX_ROUNDS - self.rounds)}; tasks left: {max(0, MAX_TASKS - self.tasks)}; tool calls left this answer: {max(0, MAX_TOOL_CALLS - self.tool_calls)}")
        if self.open_outbounds:
            lines.append(f"- {len(self.open_outbounds)} round-trip outbound search(es) still need their return search (departure_token)")
        windows = ', '.join(f'{a}→{b}: {n}' for (a, b), n in self.hotel_windows.items())
        if windows: lines.append(f'- hotel searches by stay window (max {HOTEL_PER_WINDOW} each): {windows}')
        return '\n'.join(lines)

    async def drain(self):
        # A cancelled SDK run may have a provider call already in flight. Wait for it
        # rather than starting automatic retries. Sync HTTP threads cannot be recalled.
        if self.tool_jobs:
            await asyncio.gather(*self.tool_jobs.values(), return_exceptions=True)
