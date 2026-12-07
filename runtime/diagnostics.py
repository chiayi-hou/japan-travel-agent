"""Startup diagnostic generated from the actual Agent instances (never a hardcoded list)."""
from orchestrator import build_lead, build_writer
from research_agents.specialists import researcher

def registered_tools():
    lead = build_lead()
    out = {lead.name: [t.name for t in lead.tools]}
    writer = build_writer()
    out[writer.name] = [t.name for t in writer.tools]
    for role in ('booking', 'conditions', 'activity'):
        agent = researcher(role, 'diag')
        out[role.title() + ' Agent'] = sorted(t.name for t in agent.tools)
    return out

def problems(tools):
    found = []
    if 'dispatch_research' not in tools.get('Lead Agent', []): found.append('Lead Agent has no dispatch_research')
    if tools.get('Writer'): found.append('Writer must have no tools')
    if 'search_collabo_cafe' not in tools.get('Activity Agent', []): found.append('Activity Agent has no search_collabo_cafe')
    if 'search_web' in tools.get('Activity Agent', []): found.append('Activity Agent has search_web (must not)')
    return found

def report():
    tools = registered_tools()
    lines = []
    for name, names in tools.items():
        lines.append(name)
        lines.extend(f'  - {n}' for n in names)
    lines.extend('PROBLEM: ' + p for p in problems(tools))
    return '\n'.join(lines)
