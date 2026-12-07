import json
import time
from agents import RunHooks

from runtime.context_panel import AgentContexts, redact, sdk_messages

STREAM_RESULT_LIMIT = 40000
TOOL_ERROR_PREFIX = 'An error occurred while running the tool'

def call_args(context):
    try:
        args = json.loads(getattr(context,'tool_arguments','{}') or '{}')
    except (ValueError,TypeError):
        args = {}
    return redact(args)

def call_id(context):
    return str(getattr(context,'tool_call_id','') or '')

class RecordToolCalls(RunHooks):
    def __init__(self):
        self.tool_calls = []
        self.grounding = []
    async def on_tool_end(self, context, agent, tool, result):
        raw = str(result)
        try:
            parsed = json.loads(raw)
        except (ValueError,TypeError):
            parsed = None
        if isinstance(parsed,dict) and tool.name == 'search_web' and parsed.get('status') == 'ok':
            self.grounding.append({k:parsed.get(k) for k in ('answer','sources','search_suggestions_html','retrieved_at','supports')})
        safe = json.dumps(redact(parsed),ensure_ascii=False) if parsed is not None else raw
        # The SDK converts a raised tool exception into this plain string; never present it as a normal return.
        if parsed is None and raw.startswith(TOOL_ERROR_PREFIX): status = 'error'
        elif isinstance(parsed,dict): status = parsed.get('status','error' if parsed.get('error') else 'returned')
        else: status = 'returned'
        self.tool_calls.append({'id':call_id(context),'name':tool.name,'args':call_args(context),'result':safe,
                                'status':status,'agent':agent.name})

class ProgressHooks(RecordToolCalls):
    """Emit runtime events, never simulated progress. Keep raw logs in Activity."""
    def __init__(self, emit, contexts=None):
        super().__init__()
        self.emit = emit
        self.contexts = contexts if contexts is not None else AgentContexts()
        self.usage = {}
        self.started = {}
        self.elapsed = {}
        self.grounding_keys = set()
        self.web_usage = []
        self.tool_started_at = {}
        self.lead_dispatches = 0

    async def on_agent_start(self, context, agent):
        self.started[agent.name] = time.monotonic()
        self.emit({'type':'agent_started','agent':agent.name})

    async def on_agent_end(self, context, agent, output):
        self.elapsed[agent.name] = round(time.monotonic()-self.started.get(agent.name,time.monotonic()),3)
        self.emit({'type':'agent_completed','agent':agent.name})

    async def on_llm_start(self, context, agent, system_prompt, input_items):
        # Exactly what this agent sends to the model this turn (redacted; hidden reasoning is never recorded).
        self.contexts.set(agent.name, sdk_messages(system_prompt, input_items))
        self.emit({'type':'context','agent':agent.name})

    async def on_llm_end(self, context, agent, response):
        self.contexts.add(agent.name, sdk_messages(None, response.output))
        self.emit({'type':'context','agent':agent.name})
        usage = getattr(response,'usage',None)
        row = self.usage.setdefault(agent.name,{'model_calls':0,'input_tokens':0,'output_tokens':0,'total_tokens':0,'usage_missing':0})
        row['model_calls'] += 1
        if usage is None:
            row['usage_missing'] += 1
            return
        for key in ('input_tokens','output_tokens','total_tokens'):
            value = getattr(usage,key,None)
            if isinstance(value,int): row[key] += value
            else: row['usage_missing'] += 1

    async def on_tool_start(self, context, agent, tool):
        self.tool_started_at[(agent.name,call_id(context),tool.name)] = time.monotonic()
        if tool.name=='dispatch_research': self.lead_dispatches += 1
        # Every tool of every agent (Lead included) is reported the same way; no per-tool special cases.
        self.emit({'type':'tool_started','id':call_id(context),'agent':agent.name,'tool':tool.name,'args':call_args(context)})

    async def on_tool_end(self, context, agent, tool, result):
        before = len(self.grounding)
        await super().on_tool_end(context,agent,tool,result)
        # Concurrent researchers append in completion order; find this call by its ID, never by position.
        cid = call_id(context)
        call = next((c for c in reversed(self.tool_calls) if c['id']==cid and c['name']==tool.name),self.tool_calls[-1])
        if tool.name=='search_web':
            try:
                data = json.loads(str(result))
                key = json.dumps([data.get('retrieved_at'),data.get('search_queries'),data.get('sources')],sort_keys=True)
                if key in self.grounding_keys:
                    del self.grounding[before:]
                else:
                    self.grounding_keys.add(key)
                    if data.get('usage'): self.web_usage.append(data['usage'])
            except (ValueError,TypeError,AttributeError): pass
        began = self.tool_started_at.pop((agent.name,cid,tool.name),None)
        duration = round((time.monotonic()-began)*1000) if began is not None else None
        call['duration_ms'] = duration
        self.emit({'type':'tool_completed','id':cid,'agent':agent.name,'tool':tool.name,'status':call['status'],'duration_ms':duration,'result':call['result'][:STREAM_RESULT_LIMIT]})
