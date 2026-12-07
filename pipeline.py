"""Lead -> researchers -> Writer, modelled on the skincare deep-research agent.

Lead coordinates and answers DONE (or asks a clarifying question); researcher findings are collected
in code; the Writer, which has no tools, turns those findings plus the saved trip state into TravelOutput."""
import json
import time
import re
from agents import Runner
from schemas import TravelOutput
from runtime.followup import needs_research, is_plan_entry
from runtime.followup import is_followup, provenance_answer, compact_evidence_text, _PROVENANCE, is_presentation_request
from runtime.planner import candidate_pairs, candidates_text
from runtime.search_coverage import build_coverage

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

def format_history(items):
    """Recent question/answer text, labelled unverified. Tool traces are never replayed."""
    turns, user = [], None
    for item in items or []:
        role, text = item.get('role'), _text(item.get('content'))
        if role == 'user': user = text
        elif role == 'assistant' and user is not None: turns.append((user, text)); user = None
    turns = turns[-MAX_EXCHANGES:]
    if not turns: return ''
    body = '\n\n'.join(f'User: {_clip(u, HISTORY_USER_CHARS)}\nAssistant (unverified): {_clip(a, HISTORY_ANSWER_CHARS)}' for u, a in turns)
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


async def run_pipeline(lead_agent, writer_agent, message, state, hooks, history_items, emit):
    """Returns (TravelOutput, writer_ran)."""
    history = format_history(history_items)
    if is_presentation_request(message):
        state.stop('presentation_from_existing_evidence')
        state.restore_requested = True
        emit({'type':'answered_from_evidence','agent':'Lead Agent','text':'Display repair from existing evidence; no new research or Writer.'})
        return TravelOutput(reply=presentation_reply(message, state.evidence, state.calendar)), False
    if is_followup(message):
        # A question about earlier results, prices, sources or capabilities: answer from stored evidence. No Lead, no research.
        emit({'type': 'answered_from_evidence', 'agent': 'Lead Agent', 'text': 'Question about earlier results; answered from stored evidence with no new search.'})
        state.stop('followup_from_existing_evidence')
        if _PROVENANCE.search(message):
            return TravelOutput(reply=provenance_answer(message, state.evidence)), False        # deterministic: no model call at all
        stored = compact_evidence_text(state.evidence) or 'None stored for this session.'
        out = await run_phase(writer_agent, f'{history}Current request: {message}\n\nThis asks about earlier results. Answer ONLY from the stored evidence below (keep its retrieval times and live/mock labels). Do not search and do not claim to have refreshed anything; if the evidence is insufficient, say so. Use workspace_action=keep and no blocks.\n\nStored evidence:\n{stored}', state, hooks, 4, "writer")
        res = TravelOutput.model_validate(out.final_output)
        return TravelOutput(reply=res.reply), True
    if is_plan_entry(message):
        # The user is telling us their plans (or editing the calendar): nothing to research, so the Lead is skipped.
        emit({'type': 'routed_to_writer', 'agent': 'Lead Agent', 'text': 'Plan or calendar entry from the user; no research needed, sent directly to the Writer.'})
        out = await run_phase(writer_agent, f'{history}Current request: {message}\n\nResearch findings:\n\nNone. No research was run for this request. Use only the saved trip state and the user\'s words; state no external facts.', state, hooks, 4, "writer")
        return TravelOutput.model_validate(out.final_output), True
    gated = needs_research(message)
    prompt = f'{history}Current request: {message}'
    for attempt in (1, 2):
        state.research_required = (1 if attempt == 1 else 2) if gated else 0
        lead = await run_phase(lead_agent, prompt, state, hooks, LEAD_TURNS, "lead")
        reply = str(lead.final_output or '').strip()
        if not state.findings and is_clarification(reply):
            return TravelOutput(reply=reply), False          # clarification: no Writer, workspace untouched
        if not (gated and hooks.lead_dispatches == 0):
            break
        if attempt == 1:
            emit({'type': 'research_retry', 'agent': 'Lead Agent', 'text': 'Lead finished a research request without calling dispatch_research; retrying once.'})
    else:
        emit({'type': 'research_not_started', 'agent': 'Lead Agent', 'text': 'Lead did not call dispatch_research after a retry; no answer produced.'})
        return TravelOutput(reply=NOT_STARTED), False
    # Pure event discovery needs no second LLM pass to regenerate calendar JSON.
    if state.findings and all(f.get('specialty') == 'activity' for f in state.findings) and (state.event_records or any(f.get('event_protocol') for f in state.findings)):
        n = len(state.event_records)
        dated = sum(bool(e.get('start_date') and e.get('end_date')) for e in state.event_records)
        if not n:
            return TravelOutput(reply='No in-person event record passed source validation in this search. Check Activity for retrieval errors or rejected candidates. This does not establish that no events exist.'), False
        if re.search(r'[\u4e00-\u9fff]', message) and not re.search(r'\b(?:find|search|events|cafe|show|are there)\b', message, re.I):
            reply = f'找到 {n} 筆符合研究範圍的活動紀錄，其中 {dated} 筆有來源支持的日期。請在 Workspace 的 Calendar 與 Announced Events 查看地點及連結；預約名額尚未確認，搜尋並非完整清單。'
        else:
            reply = f'I found {n} relevant event record(s), including {dated} with source-supported dates. See the Calendar and Announced Events for details and links. Reservation availability is not verified, and the search is not exhaustive.'
        return TravelOutput(reply=reply), False
    findings = format_findings(state.findings)
    cand = candidates_text(candidate_pairs(build_coverage(hooks.tool_calls)))
    if cand: findings += '\n\n' + cand
    stored = compact_evidence_text(state.evidence, 2500) if not state.findings else ''
    evidence = findings or ('None. No research was run for this request. Use only the saved trip state, the user\'s words' + (' and the stored evidence below (keep its retrieval times and live/mock labels)' if stored else '') + '; state no new external facts.' + (f'\n\nStored evidence from earlier answers:\n{stored}' if stored else ''))
    out = await run_phase(writer_agent, f'{history}Current request: {message}\n\nResearch findings:\n\n{evidence}', state, hooks, 4, "writer")
    return TravelOutput.model_validate(out.final_output), True
