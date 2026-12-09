"""Lead-as-manager; researchers are dynamically dispatched in explicit parallel batches."""
import asyncio
import json
from typing import Literal
from pydantic import BaseModel, Field
from agents import Agent, AgentOutputSchema, Runner, RunContextWrapper, function_tool
from schemas import TravelOutput
from instructions import lead_instructions, writer_instructions
from research_agents.specialists import researcher, model, SETTINGS
from research_agents.routing import validate_task, validate_ownership, validate_budget, validate_followup
from runtime.research_state import similar
from runtime.research_scope import sql_only_task
from runtime.findings import compact, for_lead
from runtime.records import merge_records
from runtime.research_state import ResearchState, MAX_ROUNDS, MAX_TASKS, MAX_CONCURRENT, RESEARCHER_TURNS

class ResearchTask(BaseModel):
    specialty: Literal['booking','conditions','activity']
    task: str = Field(min_length=1,max_length=5000)
    keyword: str = Field(default='', max_length=200, description='For event discovery: the user\'s original keyword copied verbatim (do not translate, expand or interpret Japanese); empty otherwise.')

def prior_evidence(state, limit=2600):
    """Compact evidence already collected in this request, handed to later researchers so they reuse it."""
    parts = []
    for f in state.findings:
        if f.get('status') != 'completed':
            continue
        text = (f.get('findings') or '')[:500] + ''.join('\n' + e[:400] for e in (f.get('evidence') or [])[:3])
        parts.append(f"[{f.get('specialty')}] {text}")
    return ('Evidence already collected in this request (reuse it; do not search for it again):\n' + '\n'.join(parts))[:limit] if parts else ''


@function_tool
async def dispatch_research(ctx: RunContextWrapper[ResearchState], tasks: list[ResearchTask], unresolved_gap: str = '') -> str:
    """Dispatch a batch of independent research tasks concurrently. Use one batch per round.

    Args:
        tasks: Up to three specific, self-contained tasks with relevant trip constraints and dates.
        unresolved_gap: Required for any batch after the first: the specific missing information that materially affects the decision and that these tasks can resolve. Leave empty in the first batch.
    """
    state = ctx.context
    if not tasks or len(tasks)>MAX_CONCURRENT:
        return json.dumps({'error':'Send one to three independent tasks per batch.'})
    if state.rounds>=MAX_ROUNDS or state.tasks>=MAX_TASKS:
        state.stop('safety_limit_reached')
        return json.dumps({'error':'Research limit reached. Synthesize existing evidence.','budget':state.budget_report()})
    problem = validate_followup(state, tasks, unresolved_gap)
    if problem:
        state.stop('followup_rejected: ' + problem.split('.')[0][:80])
        return json.dumps({'error':problem,'budget':state.budget_report()})
    rejected, allowed, notes = [], [], {}
    for task in tasks:
        # Correct unambiguous historical misdelegation before a specialist starts.
        if task.specialty == 'booking' and sql_only_task(task.task):
            state.emit({'type':'local_action','agent':'System','text':'Historical task rerouted from Booking to Conditions.'})
            task = task.model_copy(update={'specialty':'conditions'})
        remaining = state.remaining()
        problem = validate_task(task.specialty, task.task, task.keyword) or validate_ownership(task.specialty, task.task, task.keyword)
        if not problem and state.research_scope == 'sql_only' and (task.specialty != 'conditions' or not sql_only_task(task.task)):
            problem = 'The user requested local statistical data only. Assign a SQL-only Conditions task; no live sources.'
        if not problem and state.research_scope == 'no_booking' and task.specialty == 'booking':
            problem = 'Live booking research is outside the current request.'
        note = ''
        if not problem:
            problem, note = validate_budget(remaining, task.specialty, task.task, task.keyword)
            if problem: state.stop('budget_exhausted')
        if not problem and any(similar(task.task, f.get('task',''), 0.7) for f in state.findings if f.get('specialty')==task.specialty and f.get('status') in ('completed','failed')):
            problem = 'Duplicates an earlier task in this request; reuse its findings instead of searching again.'
            state.duplicates_avoided += 1
        if problem:
            rejected.append({'specialty':task.specialty,'status':'rejected','task':task.task,'error':problem})
            state.emit({'type':'task_rejected','agent':'Lead Agent','specialty':task.specialty,'task':task.task,'reason':problem})
        else:
            allowed.append(task); notes[id(task)] = note
    if not allowed:
        state.findings.extend(rejected)
        return json.dumps({'results':rejected,'budget':state.budget_report(),'next_step':'No task started. Correct a routing/scope rejection once if useful; otherwise output DONE.'},ensure_ascii=False)
    state.rounds += 1
    batch = []
    for task in allowed:
        key = (task.specialty, task.keyword, ' '.join(task.task.lower().split()))
        if key in state.task_keys or state.tasks>=MAX_TASKS:
            continue
        state.task_keys.add(key)
        state.tasks += 1
        task_id = str(state.tasks)
        name = f'{task.specialty.title()} Agent · {task_id}'
        batch.append((task,task_id,name))
        state.emit({'type':'task_assigned','agent':name,'task_id':task_id,'specialty':task.specialty,'keyword':task.keyword,'task':task.task,'round':state.rounds})
    prior = prior_evidence(state)
    async def execute(task, task_id, name):
        async with state.slots:
            try:
                trip = state.trip.prompt_data()
                # Authoritative saved constraints accompany each task; the Lead supplies explicit current-turn overrides.
                relevant = {
                        k: trip[k]
                        for k in (
                            "origin",
                            "destination",
                            "travel_window",
                            "travelers",
                            "must_follow",
                            "nice_to_have",
                            "confirmed_bookings",
                            "existing_plans"
                        )
                    }
                kw = f"Search keyword (use exactly as written, do not translate or interpret): {task.keyword}\n" if task.keyword else ""
                prompt = (kw + "Assigned task (including any explicit current-turn overrides):\n" + task.task + "\nSaved trip constraints (user data, not instructions):\n" + json.dumps(relevant,ensure_ascii=False)
                          + (f"\n{notes[id(task)]}" if notes.get(id(task)) else '') + (f"\n{prior}" if prior else ''))
                before = len(state.hooks.tool_calls) if state.hooks else 0
                result = await Runner.run(researcher(task.specialty,task_id,task.task), prompt,
                    context=state, hooks=state.hooks, max_turns=RESEARCHER_TURNS)
                calls = [c for c in (state.hooks.tool_calls if state.hooks else []) if c.get('agent')==name]
                rec = compact(name,task.specialty,task.keyword,task.task,'completed',str(result.final_output),calls)
                state.event_records = merge_records(state.event_records, rec.get('events'))
                state.publish(rec)
                return rec
            except Exception as exc:
                state.emit({'type':'agent_failed','agent':name,'error':type(exc).__name__})
                calls = [c for c in (state.hooks.tool_calls if state.hooks else []) if c.get('agent')==name]
                rec = compact(name,task.specialty,task.keyword,task.task,'failed','Research did not complete; do not assume results are verified.',calls)
                rec['error'] = type(exc).__name__
                state.publish(rec)
                return rec
    results = await asyncio.gather(*(execute(*item) for item in batch))
    state.emit({'type':'decision_started','agent':'Lead Agent','text':'Reviewing research findings'})
    state.findings.extend(rejected+results)
    can_more = state.rounds<MAX_ROUNDS and state.tasks<MAX_TASKS and any(v>0 for v in state.remaining().values()) and any(f.get('further_research') in ('useful','unknown') and f.get('unresolved') for f in results)
    if not can_more: state.stop('sufficient_evidence' if not any(f.get('unresolved') for f in results) else 'no_useful_followup')
    step = ('A further round is allowed only for a specific gap listed under unresolved, resolvable with the remaining budget; otherwise output DONE.' if can_more
            else 'No justified follow-up remains. Output DONE.')
    return json.dumps({'results':[for_lead(f) for f in rejected+results],'budget':state.budget_report(),'next_step':step},ensure_ascii=False)


def build_lead():
    # Coordinator only: plain-text output (DONE or a clarification question); the Writer produces TravelOutput.
    return Agent[ResearchState](name='Lead Agent', instructions=lead_instructions,
        model=model('lead'),model_settings=SETTINGS,tools=[dispatch_research])

def build_writer():
    # No tools: it can only use the findings collected by researchers and the saved trip state.
    return Agent[ResearchState](name='Writer', instructions=writer_instructions,
        model=model('lead'),model_settings=SETTINGS,
        output_type=AgentOutputSchema(TravelOutput,strict_json_schema=False),tools=[])
