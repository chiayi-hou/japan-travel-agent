"""Offline routing/tool-restriction regression tests. No network, Gemini or paid API calls.
Run with: uv run python test_routing.py
The Lead's LLM choices cannot be tested offline; these tests verify what the backend
enforces regardless of what the Lead emits, plus scraper behavior on fixtures."""
import asyncio, json
from urllib.parse import unquote
from bs4 import BeautifulSoup
from agents.tool_context import ToolContext

import orchestrator
from orchestrator import dispatch_research, ResearchTask
from research_agents.routing import validate_task
from research_agents.specialists import TOOLS, researcher
from runtime.research_state import ResearchState
from travel_context import TravelContext
from instructions import specialist_instructions, lead_instructions, BASE, LEAD_RULES, COLLABO_RULES, WRITER_RULES
from schemas import TravelOutput
import tools.collabo_cafe as cc


def names(role): return {t.name for t in TOOLS[role]}

# ---- architecture: tool access ----
def test_tool_access():
    assert 'search_web' not in names('activity') and 'search_collabo_cafe' in names('activity')
    assert 'search_web' in names('conditions') and 'search_web' in names('booking')
    assert 'search_collabo_cafe' not in names('conditions') | names('booking')
    assert 'search_web' not in {t.name for t in researcher('activity', '1').tools}
    assert 'research_mode' not in ResearchTask.model_json_schema()['properties']

# ---- validation (tests 1, 5, 7) ----
ORIGINAL_BAD = ('Search Google for the exact string "スパリク" to identify what this word represents in Japan. '
                'Check if it is slang used in a Vtuber fanbase.')

def test_validation():
    assert validate_task('activity', ORIGINAL_BAD)                       # the reported failure is blocked
    assert validate_task('activity', 'Use web search to find what スパリク stands for')
    assert validate_task('conditions', 'Search Google for upcoming anime collaboration cafes in Ikebukuro')
    assert validate_task('booking', 'Find ブルーロック pop-up store events in Tokyo', 'ブルーロック')
    assert validate_task('conditions', 'Find the exhibition dates for スパリク', 'スパリク')
    # allowed
    assert validate_task('activity', 'Search Collabo Cafe for announced events', 'スパリク') is None
    assert validate_task('conditions', 'Is there a direct airport bus from Narita Airport to Sunshine City Prince Hotel?') is None
    assert validate_task('conditions', 'Historical weather in Tokyo, Jan 10-20') is None
    assert validate_task('booking', 'Flight prices SFO to Tokyo Jan 10-20') is None

# ---- dispatch with a fake Runner ----
class FakeRunner:
    active = peak = 0
    calls = []
    @classmethod
    async def run(cls, agent, prompt, **kw):
        cls.calls.append((agent, prompt)); cls.active += 1; cls.peak = max(cls.peak, cls.active)
        await asyncio.sleep(0.05); cls.active -= 1
        class R: final_output = 'ok'
        return R()

def dispatch(tasks):
    FakeRunner.active = FakeRunner.peak = 0; FakeRunner.calls = []
    orchestrator.Runner = FakeRunner
    state = ResearchState(trip=TravelContext())
    raw = json.dumps({'tasks': tasks})
    ctx = ToolContext(context=state, tool_name='dispatch_research', tool_call_id='t1', tool_arguments=raw)
    out = asyncio.run(dispatch_research.on_invoke_tool(ctx, raw))
    out = json.loads(out)
    return state, (out['results'] if isinstance(out, dict) and 'results' in out else out)

def test_dispatch():
    # Test 1: exact keyword reaches Activity verbatim, Activity has no Google
    st, out = dispatch([{'specialty': 'activity', 'keyword': 'スパリク', 'task': 'Find announced events'}])
    agent, prompt = FakeRunner.calls[0]
    assert 'スパリク' in prompt and 'search_web' not in {t.name for t in agent.tools}
    assert out[0]['status'] == 'completed'
    # Test 7: the exact reported bad delegation, and a bypass via another researcher
    for bad in ({'specialty': 'activity', 'task': ORIGINAL_BAD},
                {'specialty': 'conditions', 'task': 'Google the upcoming スパリク anime events', 'keyword': 'スパリク'}):
        st, out = dispatch([bad])
        assert out[0]['status'] == 'rejected' and not FakeRunner.calls and st.rounds == 0 and st.tasks == 0
    # Test 5: Conditions keeps Google Search
    st, out = dispatch([{'specialty': 'conditions', 'task': 'Direct airport bus from Narita Airport to Sunshine City Prince Hotel?'}])
    assert 'search_web' in {t.name for t in FakeRunner.calls[0][0].tools}
    # Test 6: combined request runs in parallel; bad task is rejected without blocking the others
    st, out = dispatch([
        {'specialty': 'activity', 'keyword': 'ブルーロック', 'task': 'Announced events in Tokyo, Jan 2027'},
        {'specialty': 'conditions', 'task': 'Historical weather Tokyo Jan 2027'},
        {'specialty': 'booking', 'task': 'Flight calendar JFK-HND Jan 2027'}])
    assert FakeRunner.peak == 3 and [o['status'] for o in out] == ['completed'] * 3
    st, out = dispatch([{'specialty': 'activity', 'task': ORIGINAL_BAD},
                        {'specialty': 'conditions', 'task': 'Historical weather Tokyo Jan 2027'}])
    assert [o['status'] for o in out] == ['rejected', 'completed'] and len(FakeRunner.calls) == 1

# ---- scraper on fixtures (tests 2, 3, 4) ----
HOME = '<main><form method="get" action="https://collabo-cafe.com/"><input name="s"></form></main>'
def art(title, body): return f'<html><h1>{title}</h1><article><div class="entry-content"><p>{body}</p></div></article></html>'
ARTICLES = {
    'cafe': art('ブルーロック コラボカフェ in 池袋', '期間：2027年1月10日(日)～2027年1月31日(日) 会場：池袋 予約：抽選 <a href="https://x.com/bluelock_pr/status/1">X</a>'),
    'expo': art('ブルーロック展 東京', '期間：2027年1月5日～2027年2月3日 会場：東京'),
    'popup': art('ブルーロック ポップアップストア', '期間：2027年1月20日～2027年1月25日 会場：渋谷 入場：当日'),
    'online': art('ブルーロック オンライン限定グッズ予約', 'オンライン販売 予約受付：2026年12月1日～'),
}
def listing(slugs): return '<main>' + ''.join(f'<a href="/events/collabo/{s}/">{ARTICLES[s][14:40]} 期間：2027年1月10日～2027年1月31日</a>' for s in slugs) + '</main>'

def fake_pages(searched, fail=None, empty=False):
    def _page(url, trace, read_timeout=None):
        if fail is not None:
            trace.add(url, None, 0.01, 0, '', type(fail).__name__ + ': boom'); raise fail
        if '?s=' in url:
            searched.append(unquote(url)); html = '<main></main>' if empty else listing(ARTICLES)
        else:
            html = next((h for s_, h in ARTICLES.items() if f'/events/collabo/{s_}/' in url), HOME)
        trace.add(url, 200, 0.01, len(html), '')
        return BeautifulSoup(html, 'html.parser')
    return _page

def test_scraper():
    orig = cc._page; cc._DOWN_UNTIL = 0.0
    try:
        searched = []; cc._page = fake_pages(searched)
        r = cc._search('東京', '2027-01-01', '2027-01-31', 'ブルーロック', 6)
        assert searched == ['https://collabo-cafe.com/?s=ブルーロック']   # ONE search, exact keyword; location/dates not added to the query
        assert r['status'] == 'ok' and len(r['articles']) == 4         # cafe, exhibition, pop-up AND merch: no category filtering
        assert (r['search_pages_fetched'], r['candidate_articles_found'], r['articles_fetched'], r['articles_parsed'], r['errors']) == (1, 4, 4, 4, [])
        assert len(r['attempted_urls']) == 5 and r['attempted_urls'] == r['successful_urls'] and r['failed_urls'] == []
        assert len(r['candidates']) == 4 and all(c['url'] for c in r['candidates'])
        assert any('x.com/bluelock_pr' in l['url'] for a in r['articles'] for l in a['links'])
        assert all(a['article_text_ja'] for a in r['articles'])
        # unknown keyword: search page fetched, no candidates -> distinct status, no web fallback in the tool
        searched.clear(); cc._page = fake_pages(searched, empty=True)
        r = cc._search('', '', '', 'ゐゑゐゑ', 4)
        assert r['status'] == 'no_matches_in_scanned_pages' and r['search_pages_fetched'] == 1 and r['candidate_articles_found'] == 0 and any('ゐゑゐゑ' in u for u in searched)
        # technical failure is an error (not "no matches"), is traced per stage, and is not retried
        import requests as rq
        calls = []; base = fake_pages([], fail=rq.exceptions.ReadTimeout('slow'))
        cc._page = lambda *a, **k: (calls.append(a[0]), base(*a, **k))[1]
        r = cc._search('', '', '', 'スパリク', 4)
        assert r['status'] == 'error' and r['search_pages_fetched'] == 0 and r['successful_urls'] == [] and len(r['failed_urls']) == 1
        assert 'ReadTimeout' in json.dumps(r['errors']) and 'use web search' not in json.dumps(r)
        n = len(calls); r2 = cc._search('', '', '', 'ブルーロック', 4)       # cooldown: no further HTTP after a connection failure
        assert len(calls) == n and r2['status'] == 'error' and r2['attempted_urls'] == [] and 'not retrying' in json.dumps(r2['errors'])
        # the live site's search takes ~11-12 s; the timeout must comfortably exceed that
        assert cc.SEARCH_READ_TIMEOUT >= 30
    finally:
        cc._page = orig; cc._DOWN_UNTIL = 0.0

# ---- instructions and schema ----
def test_instructions():
    act = specialist_instructions('activity')
    assert 'Google Search for' not in act and 'Web Search and Information Verification' not in act
    assert 'search_collabo_cafe' in act and 'Collabo Cafe' in act
    assert 'Web Search and Information Verification' in specialist_instructions('conditions')
    assert 'research_mode' not in BASE + LEAD_RULES + COLLABO_RULES + WRITER_RULES
    assert 'search_web to discover' in BASE or 'Never use search_web to discover' in BASE
    assert 'Do not recreate event_ranges' in WRITER_RULES and 'exactly DONE' in LEAD_RULES

def test_schema():
    out = TravelOutput.model_validate({'reply': 'x', 'workspace_action': 'replace', 'blocks': [{
        'kind': 'calendar', 'title': 'Events', 'event_ranges': [
            {'title': 'A', 'start_date': '2026-12-20', 'end_date': '2027-01-10', 'excluded_dates': ['2026-12-31']},
            {'title': 'B', 'start_date': '2027-01-05', 'end_date': '2027-02-02'}]}]})
    assert len(out.blocks[0].event_ranges) == 2

# ---- live activity events, output guard (frontend/streaming work) ----
from types import SimpleNamespace
from runtime.progress_hooks import ProgressHooks
from runtime.output_guard import guard_output
from app import execute_chat, ChatRequest
import app as app_module
import pipeline

def fake_ctx(cid, args): return SimpleNamespace(tool_call_id=cid, tool_arguments=json.dumps(args))

def test_hook_events_concurrent():
    events = []; h = ProgressHooks(events.append)
    A, B = SimpleNamespace(name='Activity Agent · 1'), SimpleNamespace(name='Conditions Agent · 2')
    ta, tb = SimpleNamespace(name='search_collabo_cafe'), SimpleNamespace(name='search_flights')
    async def go():
        await h.on_tool_start(fake_ctx('a', {'keyword': 'スパリク'}), A, ta)
        await h.on_tool_start(fake_ctx('b', {'q': 1, 'departure_token': 'SECRET'}), B, tb)
        await h.on_tool_end(fake_ctx('b', {}), B, tb, json.dumps({'status': 'mock', 'departure_token': 'SECRET', 'x': 1}))
        await h.on_tool_end(fake_ctx('a', {}), A, ta, json.dumps({'status': 'error', 'articles': []}))
    asyncio.run(go())
    started = [e for e in events if e['type'] == 'tool_started']; done = {e['id']: e for e in events if e['type'] == 'tool_completed'}
    assert started[0]['args'] == {'keyword': 'スパリク'} and started[1]['args']['departure_token'] == '[redacted]'
    assert done['a']['tool'] == 'search_collabo_cafe' and done['a']['status'] == 'error'
    assert done['b']['tool'] == 'search_flights' and done['b']['status'] == 'mock'
    assert 'SECRET' not in json.dumps(events) and 'SECRET' not in json.dumps(h.tool_calls)
    by_id = {c['id']: c for c in h.tool_calls}                  # out-of-order completion keeps correct pairing
    assert by_id['a']['name'] == 'search_collabo_cafe' and by_id['b']['name'] == 'search_flights'

def _out(blocks, action='replace'):
    return TravelOutput.model_validate({'reply': 'r', 'workspace_action': action, 'blocks': blocks})
def _hooks(*results):
    return SimpleNamespace(tool_calls=[{'name': 'search_collabo_cafe', 'result': json.dumps(r, ensure_ascii=False)} for r in results])
CAL = {'kind': 'calendar', 'title': 'E', 'event_ranges': [{'title': 'A', 'start_date': '2027-01-10', 'end_date': '2027-01-12',
       'article_url': 'https://collabo-cafe.com/events/collabo/x/', 'twitter_urls': ['https://x.com/a/status/1', 'https://x.com/invented/1'],
       'reservation_url': 'https://invented.example/r', 'official_url': 'javascript:alert(1)'}]}

def test_output_guard():
    found = {'status': 'ok', 'articles': [{'article_url': 'https://collabo-cafe.com/events/collabo/x/',
             'links': [{'url': 'https://x.com/a/status/1'}]}]}
    out = guard_output(_out([CAL]), _hooks(found), 'events please')
    e = out.blocks[0].event_ranges[0]
    assert out.workspace_action == 'replace'
    assert e.article_url.endswith('/x/') and e.twitter_urls == ['https://x.com/a/status/1']   # real links kept
    assert e.reservation_url == '' and e.official_url == ''                                    # invented/unsafe dropped
    # no articles / error / budget -> no speculative investigation workspace; chat only
    for r in ({'status': 'no_matches_in_scanned_pages', 'articles': []}, {'status': 'error', 'articles': []}, {'status': 'budget_exceeded'}):
        out = guard_output(_out([{'kind': 'summary', 'title': 'Keyword Investigation'}]), _hooks(r))
        assert out.workspace_action == 'keep' and out.blocks == []
    # non-event runs untouched (e.g. weather/flights)
    out = guard_output(_out([{'kind': 'table', 'title': 'T', 'columns': ['a'], 'rows': [['b']]}]), SimpleNamespace(tool_calls=[{'name': 'search_flights', 'result': '{}'}]))
    assert out.workspace_action == 'replace' and len(out.blocks) == 1

def test_stream_events_before_final():
    # Fake the Lead run: it emits tool events through hooks while "running"; events must be queued before execute_chat returns.
    class R:
        async def run(self, agent, msg, **kw):
            if agent.name == 'Writer': return SimpleNamespace(final_output={'reply': 'ok'})
            hooks = kw['hooks']; ctx = fake_ctx('c1', {'keyword': 'k'})
            await hooks.on_tool_start(ctx, SimpleNamespace(name='Lead Agent'), SimpleNamespace(name='dispatch_research'))
            seen.append(len(events))
            await hooks.on_tool_end(ctx, SimpleNamespace(name='Lead Agent'), SimpleNamespace(name='dispatch_research'), '[]')
            return SimpleNamespace(final_output='DONE')
    events, seen = [], []
    orig = pipeline.Runner; pipeline.Runner = R()
    try:
        resp = asyncio.run(execute_chat(ChatRequest(message='hi'), events.append))
    finally: pipeline.Runner = orig
    types = [e['type'] for e in events]
    assert types[0] == 'run_started' and 'tool_started' in types and seen[0] >= 2     # emitted before the run finished
    assert all('ts' in e for e in events)                                            # every event timestamped
    assert resp.tool_calls[0]['id'] == 'c1'                                          # ids allow frontend de-duplication

if __name__ == '__main__':
    for f in (test_tool_access, test_validation, test_dispatch, test_scraper, test_instructions, test_schema, test_hook_events_concurrent, test_output_guard, test_stream_events_before_final):
        f(); print('PASS', f.__name__)
