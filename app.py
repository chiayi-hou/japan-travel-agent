import json
import logging
import os
import uuid
from pathlib import Path

import uvicorn
from dotenv import load_dotenv
ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / '.env')
import asyncio
import time
from datetime import datetime, timezone
from contextlib import suppress
from agents import Runner, SQLiteSession, set_tracing_disabled
from fastapi import FastAPI
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from travel_context import TravelContext
from schemas import TravelOutput, WorkspaceBlock, ContextChange, CalendarDay, CalendarChange
from runtime.research_state import ResearchState
from runtime.progress_hooks import ProgressHooks
from runtime.metrics import collect, log_metrics
from runtime.output_guard import guard_output
from runtime.context_panel import AgentContexts
from pipeline import run_pipeline
from calendar_extract import extract_items
from runtime.search_coverage import build_coverage
from runtime.trip_costs import compute_costs
from runtime.records import (build_records, forecast_days, reference_for_option, option_geometry, merge_records,
                             load_session_evidence, save_session_evidence, clear_session_evidence)
import runtime.diagnostics as diagnostics

set_tracing_disabled(True)
from orchestrator import build_lead, build_writer
logger = logging.getLogger(__name__)
agent = build_lead()
writer = build_writer()
MAX_RUNS_KEPT = 6
run_contexts: dict[str, AgentContexts] = {}   # run_id -> per-agent context timeline (bounded, in memory)
logger.warning('Registered tools (from live Agent instances):\n%s',diagnostics.report())

SESSIONS_DB = os.getenv('SESSIONS_DB',str(ROOT/'conversations.db'))
app = FastAPI(title='Japan Travel Decision Assistant')
app.mount('/static',StaticFiles(directory=ROOT/'static'),name='static')

class CalendarSnapshotItem(BaseModel):
    id: str = Field(max_length=80)
    kind: str = Field(default='', max_length=20)
    title: str = Field(default='', max_length=200)
    start: str = Field(default='', max_length=10)
    end: str = Field(default='', max_length=10)
    origin: str = Field(default='', max_length=30)

class ChatRequest(BaseModel):
    message: str = Field(min_length=1,max_length=10000)
    calendar: list[CalendarSnapshotItem] = Field(default_factory=list,max_length=300)   # what is on the user's calendar now
    session_id: uuid.UUID | None = None
    trip: TravelContext = Field(default_factory=TravelContext)
    evidence: dict = Field(default_factory=dict)   # compact earlier options/records the browser stored (retrieval times preserved)

class ChatResponse(BaseModel):
    response: str
    session_id: str
    run_id: str = ''
    workspace_action: str = 'keep'
    blocks: list[WorkspaceBlock] = Field(default_factory=list)
    calendar_changes: list[CalendarChange] = Field(default_factory=list)   # explicit user-requested adds/removals, validated
    coverage: list[dict] = Field(default_factory=list)   # built from real flight/hotel tool calls
    options: list[dict] = Field(default_factory=list)    # travel options with backend-computed cost summaries
    records: dict = Field(default_factory=dict)          # validated flight/hotel records straight from tool results
    calendar_updates: list[CalendarDay] = Field(default_factory=list)   # real forecast days to overlay on the persistent calendar
    context_changes: list[ContextChange] = Field(default_factory=list)
    tool_calls: list[dict] = Field(default_factory=list)
    grounding: list[dict] = Field(default_factory=list)
    error: bool = False
    metrics: dict = Field(default_factory=dict)

class ExtractRequest(BaseModel):
    confirmed_bookings: str = Field(default='',max_length=6000)
    existing_plans: str = Field(default='',max_length=6000)
    travel_window: str = Field(default='',max_length=300)

@app.post('/calendar/extract')
async def calendar_extract(body: ExtractRequest):
    """Dated items found in saved bookings/plans, so they show on the calendar before any research."""
    try:
        return {'items': await extract_items(body.confirmed_bookings,body.existing_plans,body.travel_window)}
    except Exception as exc:
        logger.error('Calendar extraction failed: %s: %s',type(exc).__name__,str(exc)[:300])
        return {'items': [], 'error': type(exc).__name__}

@app.get('/context')
def context(run_id: str, after: int = 0):
    """Incremental per-agent context timeline for the Activity panel."""
    contexts = run_contexts.get(run_id)
    return {'events': contexts.events[max(0,after):] if contexts else []}

@app.get('/')
def index():
    return FileResponse(ROOT/'index.html',headers={'Cache-Control':'no-cache'})

# Serialize requests for the same session inside this instance.
_session_locks = [asyncio.Lock() for _ in range(64)]

def session_lock(session_id):
    return _session_locks[uuid.UUID(session_id).int % len(_session_locks)]

def build_option(option, calls, records, evidence):
    """Cost roll-up, partial reference prices and date geometry, all computed in code from retrieved records."""
    prior = {'flights': (evidence or {}).get('flights') or [], 'hotels': (evidence or {}).get('hotels') or []}
    merged = {k: merge_records(prior[k], records[k]) for k in ('flights','hotels')}
    data = option.model_dump(exclude={'cost_summary'})
    summary = compute_costs(option, calls, merged)
    summary['reference'] = reference_for_option(data, merged)
    data['geometry'] = option_geometry(data)
    if data['geometry'].get('trip_nights') is not None and not data.get('trip_nights'):
        data['trip_nights'] = data['geometry']['trip_nights']
    return {**data, 'cost_summary': summary}


async def execute_chat(request: ChatRequest, emit=lambda e: None):
    session_id = str(request.session_id or uuid.uuid4())
    session = SQLiteSession(session_id, SESSIONS_DB)   # keeps question/answer text only (never tool traces)
    run_id = str(uuid.uuid4())
    contexts = AgentContexts()
    run_contexts[run_id] = contexts
    while len(run_contexts) > MAX_RUNS_KEPT:
        run_contexts.pop(next(iter(run_contexts)))
    raw_emit = emit
    def stamped(event):
        event.setdefault('ts',datetime.now(timezone.utc).isoformat())
        raw_emit(event)
    emit = stamped
    hooks = ProgressHooks(emit,contexts)
    state = ResearchState(request.trip, emit)
    state.calendar = [c.model_dump() for c in request.calendar]
    # Earlier flight/hotel/options may come from the pre-upgrade browser store.
    # Event records are restored only from backend-persisted, source-checked evidence.
    state.evidence = {k:v for k,v in request.evidence.items() if k in ('flights','hotels','options') and isinstance(v,list)} if len(json.dumps(request.evidence,default=str))<250000 else {}
    state.hooks = hooks
    started = time.monotonic()
    emit({'type':'run_started','session_id':session_id,'run_id':run_id})
    error = False
    lock = session_lock(session_id)
    def current_data(restore=False):
        records = build_records(hooks.tool_calls)
        records['events'] = list(state.event_records)
        coverage = build_coverage(hooks.tool_calls)
        weather = forecast_days(hooks.tool_calls)
        if restore:
            for k in ('flights','hotels','events'):
                records[k] = merge_records(state.evidence.get(k), records[k])
            coverage = state.evidence.get('coverage') or coverage
            weather = state.evidence.get('weather') or weather
        return records, coverage, weather

    def preserve(records, coverage, weather, options=None):
        # Keep factual data separately from conversation prose and the Writer's output.
        for k in ('flights','hotels','events'):
            state.evidence[k] = merge_records(state.evidence.get(k), records.get(k))
        if coverage:
            prior = state.evidence.get('coverage') or []
            seen = {json.dumps(x,sort_keys=True,ensure_ascii=False):x for x in prior+coverage}
            state.evidence['coverage'] = list(seen.values())[-150:]
        if weather:
            state.evidence['weather'] = list({d['date']:d for d in (state.evidence.get('weather') or [])+weather}.values())[-100:]
        if options:
            state.evidence['options'] = options
        try:
            save_session_evidence(SESSIONS_DB, session_id, state.evidence)
        except Exception as exc:
            logger.warning('Could not persist research evidence: %s',type(exc).__name__)
            emit({'type':'evidence_warning','text':'Research results are available for this response, but session persistence failed.'})

    def publish(_finding=None):
        records, coverage, weather = current_data()
        preserve(records, coverage, weather)
        if any(records.values()) or coverage or weather:
            emit({'type':'workspace_update','data':{'records':records,'coverage':coverage,'calendar_updates':weather}})

    state.publish = publish
    try:
        async with lock:
            try:
                saved = load_session_evidence(SESSIONS_DB, session_id)
            except Exception as exc:
                saved = {}
                logger.warning('Could not read session evidence: %s',type(exc).__name__)
            state.evidence.update(saved)
            history = await session.get_items()
            output, _ = await run_pipeline(agent,writer,request.message,state,hooks,history,emit)
            state.phase = 'workspace_validation'
            output = guard_output(output,hooks,request.message,state.calendar)
            # Activity records have their own path; never depend on a regenerated event block.
            if any(f.get('specialty')=='activity' for f in state.findings):
                for block in output.blocks:
                    block.event_ranges = []
                output.blocks = [b for b in output.blocks if b.kind != 'calendar' or b.calendar_days]
            records, coverage, weather = current_data(state.restore_requested)
            options = [build_option(o,hooks.tool_calls,records,state.evidence) for o in output.options]
            preserve(records, coverage, weather, options)
            await session.add_items([{'role':'user','content':request.message},{'role':'assistant','content':output.reply}])
            response = ChatResponse(response=output.reply,session_id=session_id,run_id=run_id,
                workspace_action=output.workspace_action if output.blocks else 'keep',
                blocks=output.blocks,calendar_changes=output.calendar_changes,calendar_updates=[CalendarDay(**d) for d in weather],context_changes=output.context_changes,
                coverage=coverage,records=records,options=options,
                tool_calls=hooks.tool_calls,grounding=hooks.grounding)
    except Exception as exc:
        error = True
        failed_phase = state.phase
        logger.error('Agent run failed in %s: %s: %s',failed_phase,type(exc).__name__,str(exc)[:400])
        emit({'type':'agent_failed','agent':'Writer' if failed_phase=='writer' else 'Lead Agent' if failed_phase=='lead' else 'System','error':type(exc).__name__,'phase':failed_phase})
        # Preserve independently validated records even when synthesis fails.
        records, coverage, weather = current_data()
        preserve(records, coverage, weather)
        partial = any(records.values()) or bool(coverage or weather)
        detail = ('Completed search results are preserved in the Workspace; final recommendations are incomplete.' if partial else 'No validated display records are available from this run. Check Activity before retrying.')
        response = ChatResponse(response=f'The request stopped during {failed_phase} ({type(exc).__name__}). {detail}',session_id=session_id,run_id=run_id,
            records=records,coverage=coverage,calendar_updates=[CalendarDay(**d) for d in weather],tool_calls=hooks.tool_calls,grounding=hooks.grounding,error=True)
    finally:
        await state.drain()
    # Keep full JSON internally; only cap the user-facing Activity preview.
    response.tool_calls = [{**c, 'result':c.get('result','')[:40000], 'result_truncated':len(c.get('result',''))>40000} for c in response.tool_calls]
    response.metrics = collect(state,hooks,started,error)
    log_metrics(response.metrics)
    return response

@app.post('/chat',response_model=ChatResponse)
async def chat(request: ChatRequest):
    return await execute_chat(request)

@app.post('/chat/stream')
async def chat_stream(request: ChatRequest):
    queue = asyncio.Queue()
    async def work():
        try:
            result = await execute_chat(request,queue.put_nowait)
            queue.put_nowait({'type':'final_response','data':result.model_dump(mode='json')})
        except Exception as exc:
            queue.put_nowait({'type':'stream_error','error':type(exc).__name__})
        finally:
            queue.put_nowait({'type':'run_completed'})
    async def events():
        task = asyncio.create_task(work())
        try:
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(),timeout=15)
                except asyncio.TimeoutError:
                    yield ': heartbeat\n\n'
                    continue
                yield 'data: '+json.dumps(event,ensure_ascii=False)+'\n\n'
                if event['type']=='run_completed': break
        finally:
            if not task.done():
                task.cancel()
            with suppress(asyncio.CancelledError):
                await task
    return StreamingResponse(events(),media_type='text/event-stream',headers={'Cache-Control':'no-cache','X-Accel-Buffering':'no'})

@app.post('/clear')
async def clear(session_id: uuid.UUID | None = None):
    if session_id:
        async with session_lock(str(session_id)):
            await SQLiteSession(str(session_id),SESSIONS_DB).clear_session()
            clear_session_evidence(SESSIONS_DB,str(session_id))
    return {'status':'ok'}

if __name__ == '__main__':
    uvicorn.run(app,host=os.getenv('HOST','127.0.0.1'),port=int(os.getenv('PORT','8000')))
