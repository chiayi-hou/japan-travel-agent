"""Offline deterministic regression tests; no model or API credentials required."""
import json
import tempfile
from pathlib import Path
from runtime.records import extract_event_records, merge_records, load_session_evidence, save_session_evidence, clear_session_evidence
from runtime.findings import compact
from runtime.followup import is_presentation_request
from runtime.output_guard import guard_output
from schemas import TravelOutput
from types import SimpleNamespace

URL = 'https://collabo-cafe.com/events/collabo/test-event/'
DATE = '開催期間：2026年12月19日〜2027年3月1日'
VENUE = '会場：渋谷PARCO店'
BOOK = 'https://example.com/reserve'
ARTICLE = {'article_url':URL,'title_ja':'テストカフェ','article_text_ja':DATE+'\n'+VENUE+'\n'+'あ'*45000,'evidence_ja':[DATE,VENUE], 'links':[{'url':BOOK}], 'retrieved_at':'2026-12-06T00:00:00Z'}
EVENT = {'event_type':'cafe','title':'Test Cafe','title_ja':'テストカフェ','venue':'渋谷PARCO店','start_date':'2026-12-19','end_date':'2027-03-01','article_url':URL,'date_evidence':DATE,'venue_evidence':VENUE,'reservation_url':BOOK,'official_url':'https://invented.example/','twitter_urls':[]}
def calls(article=ARTICLE):
    return [{'name':'search_collabo_cafe','status':'ok','result':json.dumps({'status':'ok','start_date':'2026-12-01','end_date':'2026-12-31','articles':[article]},ensure_ascii=False)}]
def report(*events): return 'EVENT_RECORDS: '+json.dumps(list(events),ensure_ascii=False)+'\nUNRESOLVED: none\nFURTHER_RESEARCH: not_useful'

def test_long_json_and_event_validation():
    c=calls(); assert len(c[0]['result'])>40000
    f=compact('Activity Agent','activity','','events','completed',report(EVENT),c)
    assert len(f['events'])==1 and f['event_protocol']
    e=f['events'][0]; assert e['start_date']=='2026-12-19' and e['end_date']=='2027-03-01'
    assert e['reservation_url']==BOOK and e['official_url']==''
    assert 'EVENT_RECORDS:' not in f['findings']

def test_invalid_source_and_dates():
    assert not extract_event_records(report(dict(EVENT,article_url='https://fake.example/')),calls())[1]
    assert not extract_event_records(report(dict(EVENT,venue_evidence='invented')),calls())[1]
    e=extract_event_records(report(dict(EVENT,start_date='2026-12-21')),calls())[1][0]
    assert e['start_date']==e['end_date']==''
    date='予約受付：2026年12月19日〜2027年3月1日'
    article=dict(ARTICLE,article_text_ja=date+'\n'+VENUE,evidence_ja=[date,VENUE])
    assert not extract_event_records(report(dict(EVENT,date_evidence=date)),calls(article))[1]

def test_session_evidence_and_dedup():
    e=extract_event_records(report(EVENT),calls())[1]
    assert len(merge_records(e,e))==1
    with tempfile.TemporaryDirectory() as tmp:
        db=Path(tmp)/'session.db'; save_session_evidence(db,'a',{'events':e})
        assert load_session_evidence(db,'a')=={'events':e}
        assert load_session_evidence(db,'b')=={}
        clear_session_evidence(db,'a'); assert load_session_evidence(db,'a')=={}

def test_presentation_routing():
    assert is_presentation_request('i did not see the list of events on the calendar')
    assert is_presentation_request('show me the flights you already found')
    assert not is_presentation_request('search again for flights')
    assert not is_presentation_request('I cannot find flights to Tokyo')
    assert not is_presentation_request('find new events')

def test_no_articles_preserve_workspace():
    out=TravelOutput.model_validate({'reply':'No matches','workspace_action':'replace','blocks':[{'kind':'summary','title':'Keyword Investigation'}]})
    hooks=SimpleNamespace(tool_calls=[{'name':'search_collabo_cafe','result':'{"status":"ok","articles":[]}'}])
    result=guard_output(out,hooks); assert result.workspace_action=='keep' and not result.blocks

if __name__=='__main__':
    for name,f in sorted(list(globals().items())):
        if name.startswith('test_'): f();print('PASS',name)
