"""Lead -> researchers -> Writer, modelled on the skincare deep-research agent.

Lead coordinates and answers DONE (or asks a clarifying question); researcher findings are collected
in code; the Writer, which has no tools, turns those findings plus the saved trip state into TravelOutput."""
import json
import time
import re
from agents import Runner
from schemas import TravelOutput
from runtime.local_actions import local_edit
from runtime.local_statistics import verified_comparison_output
from runtime.research_scope import request_scope
from runtime.followup import (needs_research, is_plan_entry, is_retry_synthesis, requests_no_search,
                              needs_history, calendar_edit_requested, research_response_mode)
from runtime.followup import is_followup, provenance_answer, compact_evidence_text, _PROVENANCE, is_presentation_request
from runtime.planner import candidate_pairs, candidates_text
from runtime.search_coverage import build_coverage
from runtime.records import LAST_RESEARCH_KEY, remember_research, last_research, trip_fingerprint

LEAD_TURNS = 12
MAX_EXCHANGES = 4
HISTORY_USER_CHARS = 1000
HISTORY_ANSWER_CHARS = 1500
NOT_STARTED = 'I could not start research for this request, so I have no verified data to share. Please try again.'

def _clip(text, limit):
    text = (text or '').strip()
    return text if len(text) <= limit else text[:limit] + ' [truncated]'

def _text(content):
    if isinstance(content, str): return content
    if isinstance(content, list): return ''.join(p.get('text', '') for p in content if isinstance(p, dict))
    return ''

def format_history(items, max_exchanges=MAX_EXCHANGES, user_chars=HISTORY_USER_CHARS, answer_chars=HISTORY_ANSWER_CHARS):
    """Recent question/answer text, labelled unverified. Tool traces are never replayed."""
    turns, user = [], None
    for item in items or []:
        role, text = item.get('role'), _text(item.get('content'))
        if role == 'user': user = text
        elif role == 'assistant' and user is not None: turns.append((user, text)); user = None
    turns = turns[-max_exchanges:] if max_exchanges > 0 else []
    if not turns: return ''
    body = '\n\n'.join(f'User: {_clip(u, user_chars)}\nAssistant (unverified): {_clip(a, answer_chars)}' for u, a in turns)
    return ('Earlier conversation, oldest first. Use it only to understand what the new request refers to. '
            'The assistant answers are unverified and are not evidence.\n<history>\n' + body + '\n</history>\n\n')

def format_findings(findings):
    """Compact findings for the Writer: report, exact evidence digest, gaps, blocks and errors. Raw tool results stay in Activity."""
    if not findings:
        return ''
    blocks = []
    for n, f in enumerate(findings, 1):
        head = f"Researcher result {n} ({f.get('specialty') or f.get('agent', '?')}, status: {f.get('status')})"
        task = f"Task: {f.get('task')}" + (f"\nKeyword searched (exact): {f['keyword']}" if f.get('keyword') else '')
        body = f.get('findings') or f.get('error') or ''
        extra = ''
        if f.get('evidence'): extra += '\nExact evidence from tools:\n- ' + '\n- '.join(f['evidence'])
        if f.get('unresolved'): extra += f"\nUnresolved: {f['unresolved']}"
        if f.get('blocked_tools'): extra += '\nBlocked by budget: ' + ', '.join(sorted({b['tool'] for b in f['blocked_tools']}))
        if f.get('tool_errors'): extra += '\nTool errors: ' + '; '.join(f"{e['tool']}: {e['error']}" for e in f['tool_errors'])
        blocks.append(f'{head}\n{task}\n\n{body}{extra}')
    return '\n\n---\n\n'.join(blocks)

def is_clarification(text):
    t = (text or '').strip()
    return bool(t) and t.rstrip('.').upper() != 'DONE' and t.endswith(('?', '？'))

async def run_phase(agent, prompt, state, hooks, turns, phase):
    state.phase = phase
    began = time.monotonic()
    try:
        return await Runner.run(agent, prompt, context=state, hooks=hooks, max_turns=turns)
    finally:
        state.phase_seconds[phase] = round(state.phase_seconds.get(phase, 0) + time.monotonic() - began, 3)


def presentation_reply(message, evidence, calendar):
    """Repair/re-display only existing evidence. No tool or model call."""
    events = evidence.get('events') or []
    flights = evidence.get('flights') or []
    hotels = evidence.get('hotels') or []
    is_event = bool(re.search(r'event|calendar|活動|活动|行事曆|日曆', message, re.I))
    if is_event:
        if events:
            dated = sum(bool(e.get('start_date') and e.get('end_date')) for e in events)
            return f'I found {len(events)} stored event record(s), including {dated} with source-supported dates. The Workspace will use these existing records; no new search was made.'
        if any(c.get('kind') == 'event' and c.get('origin') == 'research' for c in calendar or []):
            return 'There are earlier event entries in the calendar. I will keep them visible. No new search was made.'
        return 'I do not have saved, validated event records to restore. The earlier chat summary alone is not enough to create reliable calendar entries. No new search was made.'
    if flights or hotels:
        return f'The saved evidence includes {len(flights)} flight record(s) and {len(hotels)} hotel record(s). I will display the existing results without refreshing prices.'
    return 'I do not have saved research records for this display request. No new search was made.'


async def run_writer(writer_agent, prompt, state, hooks, mode='analysis', calendar_edit=False, snapshot=None):
    """Select only relevant instructions; retain a pending checkpoint if generation fails."""
    state.writer_mode = mode
    state.writer_calendar = calendar_edit
    if snapshot is not None:
        snapshot['status'] = 'pending'
        # Existing app.publish saves state.evidence to the session DB as well as
        # publishing structured records. Save before entering the timed model call.
        publish = getattr(state, 'publish', None)
        if callable(publish):
            publish(None)
    try:
        out = await run_phase(writer_agent, prompt, state, hooks, 4, 'writer')
        res = TravelOutput.model_validate(out.final_output)
    except Exception:
        if snapshot is not None:
            snapshot['status'] = 'failed'
        raise
    if snapshot is not None:
        snapshot['status'] = 'completed'
    if mode in ('simple', 'edit', 'reply'):
        res.options = []
    if mode in ('edit', 'reply'):
        res.blocks = []
    res.workspace_action = 'replace' if res.blocks else 'keep'
    return res


def _no_saved_report(state):
    state.restore_requested = True
    return TravelOutput(reply='I do not have a saved full research report for that attempt. Existing validated records can still be displayed, but I cannot reconstruct missing findings from chat alone. No new search was made. Paste the earlier Activity findings or explicitly ask for a new search.')


async def retry_synthesis(writer_agent, message, state, hooks, emit, snapshot):
    """Replay the original research report, never the Lead or source tools."""
    state.stop('retry_from_existing_evidence')
    emit({'type':'routed_to_writer','agent':'Writer','text':'Retry synthesis using saved research only; no new source calls.'})
    if not snapshot:
        return _no_saved_report(state), False
    if snapshot['trip_fingerprint'] != trip_fingerprint(state.trip):
        return TravelOutput(reply='The saved trip context changed after this research. I will not silently apply old results to different dates or constraints. No new search was made. Restore the original trip context or explicitly request updated research.'), False
    state.restore_requested = True
    if snapshot['mode'] == 'events':
        return TravelOutput(reply=presentation_reply('events', state.evidence, state.calendar)), False
    prompt = (f"Original request: {snapshot['request']}\n\nRetry instruction: {message}\n\n"
              f"Saved research report (captured {snapshot['captured_at']}; original scope and retrieval times still apply):\n"
              f"{snapshot['findings_text']}\n\n"
              "Reconstruct the answer using this report only. No search was made in this retry; do not claim refreshed prices, schedules or availability. "
              "Do not change trip context or calendar entries; do not regenerate event_ranges or forecast data.")
    result = await run_writer(writer_agent, prompt, state, hooks, snapshot['mode'], snapshot=snapshot)
    # Retry is presentation/synthesis, not a repeat of user-state side effects.
    result.context_changes = []
    result.calendar_changes = []
    for block in result.blocks:
        block.event_ranges = []
    result.blocks = [b for b in result.blocks if b.kind != 'calendar' or b.calendar_days]
    return result, True


async def run_pipeline(lead_agent, writer_agent, message, state, hooks, history_items, emit):
    """Returns (TravelOutput, writer_ran)."""
    state.research_scope = request_scope(message)
    snapshot = last_research(state.evidence)
    pending = bool(snapshot and snapshot['status'] in ('pending', 'failed'))
    # Explicit writer retries and reports of writer timeout take precedence over
    # display/follow-up regexes, including the phrase "do not search again".
    if is_retry_synthesis(message, pending=pending):
        return await retry_synthesis(writer_agent, message, state, hooks, emit, snapshot)
    # Explicit simple state edits have priority over research/presentation heuristics.
    edit = local_edit(message, state.trip, state.calendar)
    if edit is not None:
        state.phase = 'local_edit'
        state.stop('deterministic_state_edit')
        emit({'type':'local_action','agent':'System','text':'Handled explicit state/calendar edit directly; no model or external research.'})
        return edit, False
    if is_presentation_request(message):
        state.stop('presentation_from_existing_evidence')
        state.restore_requested = True
        emit({'type':'answered_from_evidence','agent':'Lead Agent','text':'Display repair from existing evidence; no new research or Writer.'})
        return TravelOutput(reply=presentation_reply(message, state.evidence, state.calendar)), False
    # Independent requests do not need all previous chat turns. Keep extra
    # context for referential questions; history remains explicitly unverified.
    referential = needs_history(message)
    history = format_history(history_items, max_exchanges=4 if referential else 2,
                             user_chars=700, answer_chars=800)
    writer_history = format_history(history_items, max_exchanges=2, user_chars=500, answer_chars=600) if referential else ''
    state.use_prior_evidence = referential
    if is_plan_entry(message):
        state.stop('edit_without_research')
        emit({'type':'routed_to_writer','agent':'Lead Agent','text':'Plan, preference or calendar entry from the user; no research needed, sent directly to the Writer.'})
        result = await run_writer(writer_agent,
            f'{writer_history}Current request: {message}\n\nResearch findings:\n\nNone. No research was run for this request. Use only saved trip state and user-stated facts; state no external facts.',
            state, hooks, 'edit', calendar_edit_requested(message))
        return result, True
    if requests_no_search(message) or is_followup(message):
        emit({'type':'answered_from_evidence','agent':'Lead Agent','text':'Question about earlier results; no new research.'})
        state.stop('followup_from_existing_evidence')
        if _PROVENANCE.search(message) and not requests_no_search(message):
            return TravelOutput(reply=provenance_answer(message, state.evidence)), False
        stored = compact_evidence_text(state.evidence) or 'None stored for this session.'
        if snapshot and snapshot['trip_fingerprint'] == trip_fingerprint(state.trip):
            stored = (f"Latest saved research report for: {snapshot['request']}\n"
                      f"Captured {snapshot['captured_at']}; not refreshed:\n{snapshot['findings_text']}\n\n"
                      f"Other stored structured records (use only if relevant):\n{stored}")
        visual = bool(re.search(r'\b(?:chart|table|visuali[sz]e|graph)\b|圖表|表格|視覺化',message,re.I))
        display_rule = 'Create only the requested visual block using saved evidence; no state edits.' if visual else 'Use workspace_action=keep and no blocks.'
        result = await run_writer(writer_agent,
            f'{writer_history}Current request: {message}\n\nAnswer ONLY from the saved evidence below. No new search was made. If insufficient, say so. {display_rule}\n\nStored evidence:\n{stored}',
            state, hooks, 'analysis' if visual else 'reply')
        result.context_changes = []; result.calendar_changes = []; result.options = []
        return result if visual else TravelOutput(reply=result.reply), True
    gated = needs_research(message) or state.research_scope == 'sql_only'
    # A newer research attempt must not make an older pending retry appear to
    # belong to that attempt. Do not discard history or structured records.
    if gated:
        state.evidence.pop(LAST_RESEARCH_KEY, None)
    prompt = f'{history}Current request: {message}'
    for attempt in (1, 2):
        state.research_required = (1 if attempt == 1 else 2) if gated else 0
        lead = await run_phase(lead_agent, prompt, state, hooks, LEAD_TURNS, 'lead')
        reply = str(lead.final_output or '').strip()
        if not state.findings and is_clarification(reply):
            return TravelOutput(reply=reply), False
        if not (gated and hooks.lead_dispatches == 0):
            break
        if attempt == 1:
            emit({'type':'research_retry','agent':'Lead Agent','text':'Lead finished a research request without calling dispatch_research; retrying once.'})
    else:
        emit({'type':'research_not_started','agent':'Lead Agent','text':'Lead did not call dispatch_research after a retry; no answer produced.'})
        return TravelOutput(reply=NOT_STARTED), False
    # Pure event discovery is projected by code, not by a second model pass.
    if state.findings and all(f.get('specialty') == 'activity' for f in state.findings) and (state.event_records or any(f.get('event_protocol') for f in state.findings)):
        remember_research(state.evidence, state.trip, message, format_findings(state.findings), 'events', 'completed')
        n = len(state.event_records)
        dated = sum(bool(e.get('start_date') and e.get('end_date')) for e in state.event_records)
        if not n:
            return TravelOutput(reply='No in-person event record could be validated in this search. This may be due to extraction format, source evidence, or retrieval limitations, and does not mean no events exist. Check Activity for the validation details.'), False
        if re.search(r'[\u4e00-\u9fff]', message) and not re.search(r'\b(?:find|search|events|cafe|show|are there)\b', message, re.I):
            reply = f'找到 {n} 筆符合研究範圍的活動紀錄，其中 {dated} 筆有來源支持的日期。請在 Workspace 的 Calendar 與 Announced Events 查看地點及連結；預約名額尚未確認，搜尋並非完整清單。'
        else:
            reply = f'I found {n} relevant event record(s), including {dated} with source-supported dates. See the Calendar and Announced Events for details and links. Reservation availability is not verified, and the search is not exhaustive.'
        return TravelOutput(reply=reply), False
    findings = format_findings(state.findings)
    cand = candidates_text(candidate_pairs(build_coverage(hooks.tool_calls)))
    if cand:
        findings += '\n\n' + cand
    stored = compact_evidence_text(state.evidence, 2500) if not state.findings else ''
    evidence = findings or ('None. No research was run for this request. Use only saved trip state, the user\'s words' + (' and the stored evidence below (keep original retrieval times and live/mock labels)' if stored else '') + '; state no new external facts.' + (f'\n\nStored evidence from earlier answers:\n{stored}' if stored else ''))
    mode = research_response_mode(message, state.findings, bool(cand)) if state.findings else 'analysis'
    new_snapshot = remember_research(state.evidence, state.trip, message, evidence, mode) if state.findings else None
    # The researcher must actually call the tool. This projection consumes existing evidence only.
    verified = None
    if state.research_scope == 'sql_only':
        from tools.text2sql import MAPPINGS
        verified = verified_comparison_output(message, state.trip, MAPPINGS, hooks.tool_calls)
    try:
        result = await run_writer(writer_agent, f'{writer_history}Current request: {message}\n\nResearch findings:\n\n{evidence}',
                                  state, hooks, mode, calendar_edit_requested(message), snapshot=new_snapshot)
    except Exception as exc:
        if verified is None:
            raise
        # Preserve completed research even if synthesis fails. Explicitly distinguish the fallback from an LLM answer.
        state.termination_reason = 'writer_failed_verified_table'
        emit({'type':'agent_failed','agent':'Writer','error':type(exc).__name__,'phase':'writer'})
        emit({'type':'local_action','agent':'System','text':'Writer failed; displaying only the already verified SQL comparison.'})
        verified.reply = 'The Writer could not complete its analysis. The verified database comparison is still available. ' + verified.reply
        return verified, True
    if verified is not None:
        # The Writer supplies analysis; exact cells are projected from the agent's tool result.
        result.blocks = verified.blocks
        result.workspace_action = 'replace'
    return result, True
