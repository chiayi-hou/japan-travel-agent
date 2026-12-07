"""Local evaluation metrics, separate from user-facing API budget controls."""
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock

_LOCK = Lock()

def collect(state, hooks, started, error):
    rows = hooks.usage
    return {'timestamp':datetime.now(timezone.utc).isoformat(),
            'elapsed_seconds':round(time.monotonic()-started,3), 'error':error,
            'last_phase':state.phase,'phase_seconds':state.phase_seconds,
            'validated_events':len(state.event_records),
            'rounds':state.rounds,'research_tasks':state.tasks,
            'tool_calls':len(hooks.tool_calls),'source_tool_calls_requested':state.tool_calls,'unique_source_invocations':state.unique_calls,
            'reused_source_invocations':state.reused_calls,'budget_blocked_calls':state.blocked_calls,'duplicate_calls_avoided':state.duplicates_avoided,'termination_reason':state.termination_reason or ('no_research' if not state.rounds else 'completed'),'exhausted_tools':sorted(state.exhausted),'paid_tool_attempts':state.paid_counts,
            'agent_usage':rows,'agent_elapsed_seconds':hooks.elapsed,
            'input_tokens':sum(x['input_tokens'] for x in rows.values()),
            'output_tokens':sum(x['output_tokens'] for x in rows.values()),
            'total_tokens':sum(x['total_tokens'] for x in rows.values()),
            'web_search_usage':hooks.web_usage,
            'note':'SDK usage excludes nested Google Search model usage shown separately. Paid tool attempts are not billed request counts; consult provider dashboards. Missing usage may undercount.'}

def log_metrics(metrics):
    path = Path(os.getenv('TRAVEL_METRICS_PATH','data/evaluation_log.jsonl'))
    try:
        with _LOCK:
            path.parent.mkdir(parents=True,exist_ok=True)
            with path.open('a',encoding='utf-8') as f: f.write(json.dumps(metrics,ensure_ascii=False)+'\n')
    except OSError:
        # Metrics failure must not discard a completed answer.
        pass
