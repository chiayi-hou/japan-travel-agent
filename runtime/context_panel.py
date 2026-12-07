"""Per-agent context recorder for the Activity panel's timeline (adapted from the skincare deep-research agent).

AgentContexts keeps, for every agent in a run, the exact message list it sent to the model on each turn
(system prompt, input, tool calls and tool results, replies), as a timeline of events with a sequence number.
The browser fetches events incrementally via GET /context?run_id=...&after=N.
Messages are redacted before storage; hidden reasoning items are never recorded.
"""
import json
import re

SENSITIVE_KEYS = {'departure_token', 'api_key', 'access_token', 'booking_token', 'password', 'secret', 'authorization'}


def redact(obj):
    if isinstance(obj, dict):
        return {k: ('[redacted]' if str(k).lower() in SENSITIVE_KEYS else redact(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [redact(x) for x in obj]
    return obj


def redact_text(text):
    """Redact credential-like keys inside a JSON string; plain text passes through unchanged."""
    if not isinstance(text, str):
        return text
    try:
        return json.dumps(redact(json.loads(text)), ensure_ascii=False)
    except (ValueError, TypeError):
        return re.sub(r'(?i)(departure_token|api_key|access_token|booking_token)(["\']?\s*[:=]\s*["\']?)[^"\'\s,}]+', r'\1\2[redacted]', text)


class AgentContexts:
    """Several agents' contexts, and when each message entered them.

    events is the timeline the panel draws, in the order things happened:
      {"type": "message", "agent", "message"}  a message entered the agent's context. A new
          message gets its own row. With "at", it belongs on that earlier event's row instead:
          "from" names the agent that wrote it (a shared conversation, like a handoff's), and
          without "from" it stands in for the message at the same position in the copy (a
          handoff's swapped instructions).
      {"type": "context", "agent", "total"}    the agent started a fresh context, not a grown one
    Every event carries its seq, which "at" refers to.
    """

    def __init__(self):
        self.contexts: dict[str, list[dict]] = {}
        self.events: list[dict] = []
        self._born: dict[str, tuple[str, int]] = {}  # message key -> (agent, seq) where it first appeared
        self._shown: dict[tuple[str, int], int] = {}  # (agent, position in its context) -> seq
        self._after: dict[int, int] = {}  # seq of a message -> the original of the message before it

    def set(self, agent: str, messages: list[dict], own: bool = False) -> None:
        """Record the whole context an agent sends to the model. own: the new messages are the
        agent's own, like its reply, so they're never copies of another agent's."""
        old = self.contexts.get(agent)
        grown = bool(old) and messages[: len(old)] == old
        start = len(old) if grown else 0
        self.contexts[agent] = list(messages)
        keys = self._keys(messages)
        born = [self._born.get(k) for k in keys]
        # Messages another agent wrote: this context shares (part of) that agent's conversation.
        # A system prompt is never shared: copies of one agent have the same one, but not a conversation.
        # A tool result goes with its call: when two agents make the same call, each result is its own.
        # But a result to this agent's call that another agent saw first (a handoff's) is a copy.
        copied = ["from" in self.events[self._shown[(agent, i)]] for i in range(start)]
        for i in range(start, len(messages)):
            role = messages[i].get("role")
            ours = i - 1 < start and born[i] and self._after.get(born[i][1]) == self._original(agent, i - 1)
            follows = role != "tool" or (i > 0 and (copied[i - 1] or ours))
            copied.append(bool(born[i] and born[i][0] != agent and not own and role != "system" and follows))
        copies = [i for i in range(start, len(messages)) if copied[i]]
        source = born[copies[0]][0] if copies else None
        if not grown:
            self._log(agent, "context", total=len(messages))
        for i in range(start, len(messages)):
            if copied[i]:
                fields = {"from": born[i][0], "at": born[i][1]}  # show it beside the original
            elif not old and copies and i < copies[-1] and (source, i) in self._shown:
                # An agent's first context, copied from another: line a swapped message up with the one it replaces
                fields = {"at": self._shown[(source, i)]}
            else:
                fields = {}  # new to the conversation: its own row, now
            seq = self._log(agent, "message", message=messages[i], **fields)
            self._born.setdefault(keys[i], (agent, seq))
            self._shown[(agent, i)] = seq
            if i > 0:
                self._after[seq] = self._original(agent, i - 1)

    def add(self, agent: str, messages: list[dict]) -> None:
        """Record the model's reply, appended to the agent's context."""
        self.set(agent, self.contexts.get(agent, []) + list(messages), own=True)

    def _original(self, agent: str, i: int) -> int | None:
        """The seq of the message at position i of the agent's context, or of the original it copies."""
        seq = self._shown.get((agent, i))
        event = self.events[seq] if seq is not None else {}
        return event["at"] if "from" in event else seq

    @staticmethod
    def _keys(messages: list[dict]) -> list[str]:
        """A message's identity: its content plus how many identical ones came before it, so a
        second, identical tool result is still new, but the same conversation copied elsewhere is not."""
        counts: dict[str, int] = {}
        keys = []
        for message in messages:
            text = json.dumps(message, sort_keys=True, default=str)
            counts[text] = counts.get(text, 0) + 1
            keys.append(f"{counts[text]}:{text}")
        return keys

    def _log(self, agent: str, kind: str, **fields) -> int:
        seq = len(self.events)
        self.events.append({"seq": seq, "agent": agent, "type": kind, **fields})
        return seq


def _text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):  # [{"type": "output_text", "text": ...}, ...]
        return "".join(part.get("text", "") for part in content if isinstance(part, dict))
    return json.dumps(content)


def _arguments(raw):
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return raw


def from_agents_sdk(system_prompt: str | None, items: list[dict]) -> list[dict]:
    """Agents SDK input or output items -> the panel's {role, content, tool_calls} messages."""
    messages = [{"role": "system", "content": system_prompt}] if system_prompt else []
    for item in items:
        kind = item.get("type")
        if kind == "function_call":
            call = {"name": item.get("name"), "arguments": _arguments(item.get("arguments"))}
            if messages and messages[-1].get("tool_calls") is not None:
                messages[-1]["tool_calls"].append(call)  # parallel calls share one assistant turn
            else:
                messages.append({"role": "assistant", "content": None, "tool_calls": [call]})
        elif kind == "function_call_output":
            messages.append({"role": "tool", "content": _text(item.get("output"))})
        elif kind == "reasoning":
            continue
        elif "role" in item:
            messages.append({"role": item["role"], "content": _text(item.get("content"))})
    return messages


# --- OpenAI Agents SDK ---


def _plain(value):
    """Make SDK items (TypedDicts and pydantic models) JSON-safe."""
    if hasattr(value, "model_dump"):
        return value.model_dump(exclude_none=True)
    return json.loads(json.dumps(value, default=str))


def redact_message(message):
    """Redact one panel message ({role, content, tool_calls})."""
    out = dict(message)
    if isinstance(out.get('content'), str):
        out['content'] = redact_text(out['content'])
    if out.get('tool_calls'):
        out['tool_calls'] = [{**c, 'arguments': redact(c['arguments']) if isinstance(c.get('arguments'), (dict, list)) else redact_text(c.get('arguments'))} for c in out['tool_calls']]
    return out


def sdk_messages(system_prompt, items):
    """SDK items -> redacted panel messages."""
    return [redact_message(m) for m in from_agents_sdk(system_prompt, [_plain(i) for i in items])]
