"""Offline regression fixtures; no live sources or model calls."""
import json
from runtime.records import extract_event_records
from runtime.findings import compact

URL='https://collabo-cafe.com/events/collabo/test-event/'
LINK='https://example.org/tickets/'
VENUE='東京・池袋のちいかわパーク'
DATES='期間: 2026年12月26日〜2027年1月13日'
ARTICLE={'article_url':URL,'article_text_ja':VENUE+'\n'+DATES,'evidence_ja':[VENUE,DATES],'links':[{'url':LINK}]}
CALLS=[{'name':'search_collabo_cafe','result':json.dumps({'status':'ok','start_date':'2026-12-25','end_date':'2026-12-30','articles':[ARTICLE]})}]
EVENT={'title':'Test greeting','venue':'Test Venue','venue_evidence':VENUE,'event_type':'exhibition','start_date':'2026-12-26','end_date':'2027-01-13','date_evidence':DATES,'article_url':f'[{URL}]({URL})','reservation_url':f'[Tickets]({LINK})'}
def report(item): return 'EVENT_RECORDS: '+json.dumps([item],ensure_ascii=False)+'\nUNRESOLVED: none\nFURTHER_RESEARCH: not_useful'

notes=[]
_, rows=extract_event_records(report(EVENT),CALLS,notes)
assert len(rows)==1 and rows[0]['article_url']==URL and rows[0]['reservation_url']==LINK
assert rows[0]['start_date']=='2026-12-26' and rows[0]['end_date']=='2027-01-13'
broken=report(EVENT).replace('Test Venue',r'池袋 B1F\u3%E3・1F')
notes=[]
_,rows=extract_event_records(broken,CALLS,notes)
assert len(rows)==1 and rows[0]['venue']==VENUE and notes
assert rows[0]['start_date']=='2026-12-26'
assert 'Event validation:' in compact('Activity Agent','activity','ちいかわ','events','completed',broken,CALLS)['findings']
assert not extract_event_records(report(dict(EVENT,article_url='[Fake](https://fake.example/)')),CALLS)[1]
assert not extract_event_records(broken.replace(VENUE,'invented venue'),CALLS)[1]
assert not extract_event_records(report(dict(EVENT,title='Test Venue')).replace('Test Venue',r'\u3%E3'),CALLS)[1]
assert extract_event_records(report(dict(EVENT,date_evidence='invented')),CALLS)[1][0]['start_date']==''
print('PASS wrapped links, malformed venue escape, source membership, venue/date validation and diagnostic reporting')
