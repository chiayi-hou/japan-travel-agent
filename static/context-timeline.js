'use strict';
// Agent context timeline for the Activity tab (ported from the skincare deep-research agent's context panel).
// A column per agent and a row per message, in the order things happened: the exact messages each agent
// sent to the model (system prompt, input, tool calls and results, replies). Everything is rendered with
// textContent/text nodes; nothing from the model or tools is ever interpreted as HTML.
(function () {
  const FOLD = 700;
  let timeline = null, selected = null;
  const runs = new Map();
  const MAX_HISTORY = 20;
  const root = () => document.getElementById('contextTimeline');

  function formatToolCalls(calls) {
    return (calls ?? []).map(call => {
      const name = call.name ?? call.function?.name;
      let args = call.arguments ?? call.function?.arguments;
      if (typeof args === 'string') { try { args = JSON.parse(args); } catch {} }
      const lines = args && typeof args === 'object'
        ? Object.entries(args).map(([k, v]) => k + ': ' + (typeof v === 'string' ? v : JSON.stringify(v, null, 2)))
        : [String(args ?? '')].filter(Boolean);
      return lines.length ? name + '(\n' + lines.map(l => '  ' + l.replaceAll('\n', '\n  ')).join('\n') + '\n)' : name + '()';
    }).join('\n');
  }

  function block(label, text, fold = FOLD) {
    const div = document.createElement('div'), role = document.createElement('div');
    div.className = 'ctx-msg ' + String(label).replace(/[^a-z]/gi, '');
    role.className = 'ctx-role'; role.textContent = label; div.append(role);
    text = String(text ?? '');
    if (text.length > fold) {
      const d = document.createElement('details'), s = document.createElement('summary');
      s.textContent = text.slice(0, 240) + '… (' + text.length + ' characters)';
      d.append(s, text); div.append(d);
    } else div.append(text);
    return div;
  }

  function place(cell, agent, row) {
    cell.style.gridColumn = timeline.agents.indexOf(agent) + 1;
    cell.style.gridRow = row;
    timeline.grid.append(cell);
  }

  function addAgent(agent) {
    timeline.agents.push(agent);
    const head = document.createElement('div');
    head.className = 'ctx-head'; head.textContent = agent;
    timeline.heads[agent] = head;
    place(head, agent, 1);
    timeline.grid.style.setProperty('--ctx-cols', timeline.agents.length);
  }

  function cellFor(e) {
    if (e.type === 'message') {
      const m = e.message, b = block(m.role, m.content ?? formatToolCalls(m.tool_calls));
      if (e.from) { b.classList.add('copied'); b.querySelector('.ctx-role').textContent += ' (from ' + e.from + ')'; }
      return b;
    }
    if (e.type !== 'context' || !timeline.rows[e.agent]) return null;   // an agent's first context needs no divider
    const note = document.createElement('div');
    note.className = 'ctx-note'; note.textContent = 'new context (' + e.total + ' messages)';
    return note;
  }

  function render(events) {
    const host = root(); if (!host) return;
    if (!timeline) {
      host.replaceChildren();
      const grid = document.createElement('div'); grid.className = 'ctx-grid'; host.append(grid);
      timeline = { grid, seq: 0, row: 1, agents: [], heads: {}, rows: {}, waiting: {}, rowOf: {}, taken: new Set() };
    }
    let last = null;
    for (const e of events) {
      if (e.seq < timeline.seq) continue;
      timeline.seq = e.seq + 1;
      if (!timeline.agents.includes(e.agent)) addAgent(e.agent);
      last = e.agent;
      const cell = cellFor(e);
      if (cell) {
        let row = timeline.rowOf[e.at];
        if (row !== undefined && timeline.taken.has(e.agent + '|' + row)) row = undefined;
        if (row === undefined) {
          row = ++timeline.row;
          for (const other of timeline.agents)           // agents waiting on a tool call get a dashed line through the new row
            if (other !== e.agent && timeline.waiting[other]) {
              const wait = document.createElement('div'); wait.className = 'ctx-wait'; place(wait, other, row);
            }
        }
        timeline.rowOf[e.seq] = row; timeline.taken.add(e.agent + '|' + row);
        place(cell, e.agent, row);
        timeline.rows[e.agent] = (timeline.rows[e.agent] ?? 0) + 1;
      }
      if (e.type === 'context') timeline.waiting[e.agent] = false;
      if (e.type === 'message' && !e.from) timeline.waiting[e.agent] = e.message.role === 'assistant' && !!e.message.tool_calls;
    }
    if (last) for (const [agent, head] of Object.entries(timeline.heads)) head.classList.toggle('active', agent === last);
  }

  function entry(runId) {
    if (!runs.has(runId)) {
      runs.set(runId, {events: [], next: 0, queue: Promise.resolve()});
      while (runs.size > MAX_HISTORY) runs.delete(runs.keys().next().value);
    }
    return runs.get(runId);
  }
  function emptyNote() {
    const h = root(); if (!h) return;
    const p = document.createElement('p'); p.className = 'muted';
    p.textContent = 'No model messages recorded for this request in this tab. Local actions need no model; an unfinished or unavailable trace may also be empty.';
    h.replaceChildren(p);
  }
  function select(runId) {
    const id = runId || null;
    if (selected === id && timeline) return;
    selected = id; timeline = null;
    const events = runs.get(id)?.events || [];
    if (events.length) render(events); else emptyNote();
  }
  async function load(runId, r) {
    const res = await fetch('/context?run_id=' + encodeURIComponent(runId) + '&after=' + r.next);
    if (!res.ok || runs.get(runId) !== r) return;
    const events = ((await res.json()).events || []).filter(e => e.seq >= r.next);
    if (runs.get(runId) !== r || !events.length) return;
    r.events.push(...events); r.next = events[events.length-1].seq + 1;
    if (selected === runId) render(events);
  }
  window.selectContext = select;
  window.showContext = runId => {
    if (!runId) return Promise.resolve();
    const r = entry(runId);
    r.queue = r.queue.then(() => load(runId, r)).catch(() => {});
    return r.queue;
  };
  window.resetContext = () => { runs.clear(); selected = null; timeline = null; const h = root(); if (h) h.replaceChildren(); };
})();
