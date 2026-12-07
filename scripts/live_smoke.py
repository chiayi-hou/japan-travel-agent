"""LIVE Gemini integration smoke test (Level 3b). Needs Vertex credentials; costs a few model calls.
Run:  FLIGHT_MODE=mock HOTEL_MODE=mock WEB_SEARCH_MODE=mock uv run python scripts/live_smoke.py
Collabo Cafe and Open-Meteo are contacted live; flights, hotels and Google Search stay mocked.
Reports which tools each agent actually called; this is the only place model tool-selection is tested."""
import asyncio, os, sys, uuid
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('FLIGHT_MODE', 'mock'); os.environ.setdefault('HOTEL_MODE', 'mock'); os.environ.setdefault('WEB_SEARCH_MODE', 'mock')
from app import execute_chat, ChatRequest

CASES = [
    ('What are some announced スパリク events?', 'search_collabo_cafe', True),
    ('Compare historical weather in Tokyo in April and May.', 'analyze_historical_weather', True),
    ('Find round-trip flights from JFK to Tokyo from May 14 to May 22, 2027.', 'search_flights', True),
    ('Find hotels in Ikebukuro from May 15 to May 22, 2027.', 'search_japan_hotels', True),
    ('Summarize my current travel preferences.', None, False),
]

async def main():
    failures = 0
    for prompt, tool, dispatch in CASES:
        resp = await execute_chat(ChatRequest(message=prompt, session_id=uuid.uuid4()))
        calls = [(c['agent'], c['name'], c['status']) for c in resp.tool_calls]
        names = {n for _, n, _ in calls}
        ok = (('dispatch_research' in names) == dispatch) and (tool is None or tool in names) and 'search_web' not in {n for a, n, _ in calls if a.startswith('Activity')}
        failures += not ok
        print(('PASS' if ok else 'FAIL'), prompt, '\n   ', calls)
    sys.exit(1 if failures else 0)

asyncio.run(main())
