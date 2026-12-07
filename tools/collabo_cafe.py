"""Bounded, read-only discovery of Collabo Cafe articles. No LLM or paid API calls."""
import json
import re
import time
from datetime import date, datetime, timezone
from urllib.parse import urljoin, urlsplit, urlunsplit, urlencode, parse_qsl
from urllib.robotparser import RobotFileParser
from functools import lru_cache
from threading import Lock
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup
from agents import function_tool

BASE = 'https://collabo-cafe.com/'
HOST = 'collabo-cafe.com'
UA = 'JapanTravelResearch/1.0'
REGIONS = {'東京':'tokyo','池袋':'ikebukuro','秋葉原':'akihabara','大阪':'osaka', '名古屋':'nagoya','福岡':'fukuoka','仙台':'sendai','札幌':'sapporo'}
ALIASES = dict(zip(['tokyo','ikebukuro','akihabara','osaka','nagoya','fukuoka','sendai','sapporo'], REGIONS))
CAFE = BASE+'events/category/cafe/'
LOCK = Lock()
LAST = 0.0
MAX_BYTES = 3_000_000


def _site(url):
    p = urlsplit(url)
    return p.scheme == 'https' and p.netloc == HOST


SEARCH_READ_TIMEOUT = 45   # the site's own search is slow: measured 10.8-12.0 s to first byte (uncached)
PAGE_READ_TIMEOUT = 20     # articles and listings are normally cached (<1 s)
COOLDOWN_SECONDS = 120     # after a connection failure, do not hit the site again for this long
_DOWN_UNTIL = 0.0


class Trace:
    """Every HTTP request attempted by one tool call, so each stage's success or failure is visible."""

    def __init__(self):
        self.requests = []

    def add(self, url, status=None, elapsed=0.0, size=0, redirect='', error=''):
        self.requests.append({'url': url, 'status': status, 'elapsed_ms': round(elapsed * 1000), 'bytes': size,
                              'redirect': redirect, 'error': error})

    def urls(self, ok):
        return [r['url'] for r in self.requests if (r['status'] == 200 and not r['error']) == ok]


def _sanitize(exc):
    return f'{type(exc).__name__}: {str(exc)[:200]}'


def _connection_problem(exc):
    return isinstance(exc, (requests.exceptions.Timeout, requests.exceptions.ConnectionError))


def _get(url, trace, read_timeout=PAGE_READ_TIMEOUT):
    global LAST
    if not _site(url):
        raise ValueError('Only HTTPS collabo-cafe.com requests are allowed')
    # Serialize requests and space them out across threads in this process.
    with LOCK:
        time.sleep(max(0, 1.2-(time.monotonic()-LAST)))
        began = time.monotonic(); status = None; size = 0; redirect = ''
        try:
            with requests.get(url, headers={'User-Agent':UA}, timeout=(5,read_timeout), stream=True, allow_redirects=False) as r:
                status = r.status_code
                redirect = r.headers.get('Location', '') if 300 <= status < 400 else ''
                if status != 200:
                    raise ValueError(f'Unexpected HTTP status {status}' + (f'; redirect to {redirect}' if redirect else ''))
                chunks=[]
                for chunk in r.iter_content(65536):
                    size += len(chunk)
                    if size > MAX_BYTES:
                        raise ValueError('Response too large')
                    chunks.append(chunk)
                body = b''.join(chunks)
            trace.add(url, status, time.monotonic()-began, size, redirect)
            return body
        except Exception as exc:
            trace.add(url, status, time.monotonic()-began, size, redirect, _sanitize(exc))
            raise
        finally:
            LAST=time.monotonic()


_ROBOTS = {}


def _robots(hour, trace):
    # Cached for an hour (successes only, so a failed fetch is not remembered as 'allowed').
    if hour in _ROBOTS: return _ROBOTS[hour]
    try:
        raw=_get(BASE+'robots.txt',trace).decode('utf-8',errors='replace')
    except requests.HTTPError as exc:
        if exc.response is not None and exc.response.status_code == 404:
            raw='User-agent: *\nDisallow:'
        else:
            raise
    rp=RobotFileParser(); rp.parse(raw.splitlines())
    _ROBOTS.clear(); _ROBOTS[hour]=rp
    return rp


def _page(url, trace, read_timeout=PAGE_READ_TIMEOUT):
    rules=_robots(int(time.time()//3600), trace)
    if not rules.can_fetch(UA,url):
        raise ValueError('Site robots.txt does not allow this URL')
    delay=rules.crawl_delay(UA) or rules.crawl_delay('*') or 0
    if delay>1.2:
        raise ValueError('Site requests a longer crawl delay than this tool allows')
    return BeautifulSoup(_get(url,trace,read_timeout),'html.parser')


def _clean(s):
    return re.sub(r'\s+',' ',s).strip()


def _article_url(href):
    u=urlsplit(urljoin(BASE,href or ''))
    if not _site(u.geturl()) or not re.fullmatch(r'/events/collabo/[^/]+/?',u.path):
        return None
    return urlunsplit(('https',HOST,u.path.rstrip('/')+'/', '', ''))


def _period(text):
    # Only parse a labelled listing period, never a publication/booking date.
    m=re.search(r'期間\s*[:：]?\s*(\d{4})年\s*(\d{1,2})月\s*(\d{1,2})日\s*(?:\([^)]*\)|（[^）]*）)?\s*[〜～~–―-]\s*(?:(\d{4})年\s*)?(\d{1,2})月\s*(\d{1,2})日',text)
    if not m: return None
    y,mo,d,y2,mo2,d2=m.groups()
    try:
        start=date(int(y),int(mo),int(d)); end=date(int(y2 or y),int(mo2),int(d2))
        if not y2 and end<start: end=end.replace(year=end.year+1)
        return (start.isoformat(),end.isoformat()) if end>=start else None
    except ValueError: return None


def _listing(soup):
    root=soup.find('main') or soup
    items={}
    for a in root.select('a[href]'):
        url=_article_url(a.get('href'))
        if not url: continue
        text=_clean(a.get_text(' ',strip=True))
        if not text: continue
        if url not in items or len(text)>len(items[url]): items[url]=text[:1800]
    return [{'url':u,'listing':t,'period':_period(t)} for u,t in items.items()]


def _extract(soup,url):
    title=soup.find('h1') or soup.find('title')
    title=_clean(title.get_text(' ',strip=True)) if title else ''
    root=soup.select_one('article .entry-content, article .post-content, article .article-content, .entry-content') or soup.find('article') or soup.find('main') or soup
    for el in root.select('nav, footer, header, aside, script, style, .related-posts, .related, .share, .sns-share, .author, .advertisement, .recommend, .recommend-posts, .related-articles, .article-related, .adsbygoogle'):
        el.decompose()
    # Keep source evidence compact, prioritize venue/date/admission/booking rows.
    keys=re.compile(r'開催|会場|店舗|住所|所在地|アクセス|期間|営業時間|予約|入場|入店|受付|抽選|先着|整理券|当日|空席|料金|利用|キャンセル|公式|定員|制限|注文|詳細|チケット|フリー|時間|営業')
    evidence=[]; seen=set(); total=0
    nodes=root.select('p, tr, li, h2, h3, h4, blockquote')
    def priority(el):
        t=_clean(el.get_text(' ',strip=True))
        return 0 if el.name=='tr' or re.search(r'開催期間|開催場所|会場|店舗|入場|入店|抽選|整理券|営業時間|予約方法|チケット|休業|休館|定休日',t) else 1
    for el in sorted(nodes,key=priority):
        t=_clean(el.get_text(' ',strip=True))
        if not t or t in seen or not keys.search(t): continue
        if len(t)>1500: t=t[:1500]+'…'
        if total+len(t)>4500: continue
        seen.add(t); evidence.append(t); total+=len(t)
    # Preserve surrounding context, including table rows and embedded announcements.
    article_text = root.get_text('\n', strip=True)
    text_limit = 6500
    article_text_truncated = len(article_text) > text_limit
    if article_text_truncated:
        article_text = article_text[:4300] + '\n[Middle omitted; see prioritized evidence and source article]\n' + article_text[-2200:]
    links=[]; seen=set()
    for a in root.select('a[href]'):
        u=urljoin(url,a.get('href','')); p=urlsplit(u)
        if p.scheme not in ('http','https') or not p.hostname or p.username or p.password: continue
        host=p.hostname.lower(); label=_clean(a.get_text(' ',strip=True))[:150]
        context=_clean((a.find_parent('tr') or a.find_parent('p') or a).get_text(' ',strip=True))[:300]
        social=host in ('x.com','www.x.com','twitter.com','www.twitter.com','mobile.twitter.com')
        if social and re.match(r'^/(?:intent|share|home|search|i/flow)(?:/|$)',p.path): continue
        # Product detail links are not event booking links; keep only meaningful store links.
        if host in ('anime-store.jp','www.anime-store.jp') and p.path.startswith('/products/'): continue
        if social and p.path.startswith('/hashtag/'): continue
        if social: kind='x_twitter'
        elif host=='t.co': kind='short_link_unresolved'
        elif host==HOST: continue
        elif re.search(r'予約|チケット|申込|申し込|受付',label+' '+context): kind='reservation_candidate'
        elif re.search(r'公式|特設|詳細',label+' '+context): kind='official_candidate'
        else: continue
        if u in seen: continue
        seen.add(u); links.append({'kind':kind,'url':u,'label':label,'context':context})
    links.sort(key=lambda x: {'x_twitter':0,'reservation_candidate':1,'official_candidate':2,'short_link_unresolved':3}[x['kind']])
    return {'article_url':url,'title_ja':title,'article_text_ja':article_text,'article_text_truncated':article_text_truncated,'evidence_ja':evidence,'links':links[:24], 'retrieved_at':datetime.now(timezone.utc).isoformat()}


def _search_url(keyword):
    # Verified against the live page: <form method="get" action="https://collabo-cafe.com/"><input name="s">.
    return BASE+'?'+urlencode({'s':keyword})


def _result(trace, status, loc, start, end, keyword, event_type, **extra):
    base={'status':status,'source':'Collabo Cafe (editorial; not booking availability)','location':loc,'start_date':start.isoformat(),
          'end_date':end.isoformat() if end else None,'keyword_ja':keyword,'event_type':event_type,
          'attempted_urls':[r['url'] for r in trace.requests],'successful_urls':trace.urls(True),
          'failed_urls':[{'url':r['url'],'error':r['error']} for r in trace.requests if r['error'] or r['status']!=200],
          'requests':trace.requests,'search_pages_fetched':0,'candidate_articles_found':0,'articles_fetched':0,'articles_parsed':0,
          'candidates':[],'articles':[],'errors':[]}
    base.update(extra)
    return base


def _search(location='',start_date='',end_date='',keyword='',max_results=6,event_type='any'):
    global _DOWN_UNTIL
    trace=Trace()
    today=datetime.now(ZoneInfo('Asia/Tokyo')).date()
    start=date.fromisoformat(start_date) if start_date else today
    end=date.fromisoformat(end_date) if end_date else (start if start_date else None)
    if end and end<start: raise ValueError('end_date must be on or after start_date')
    loc=location.strip(); loc=ALIASES.get(loc.lower(),loc)
    keyword=keyword.strip(); max_results=max(1,min(int(max_results),8))
    out=lambda status,**kw: _result(trace,status,loc,start,end,keyword,event_type,**kw)
    if time.monotonic()<_DOWN_UNTIL:
        return out('error',errors=['Collabo Cafe was unreachable moments ago; not retrying yet. Report this as a connection problem, not as an unknown keyword.'],
                   limitations=['No HTTP request was made (cooldown after a connection failure).'])
    # One request per keyword: the site's own search with the exact keyword. Location and dates are NOT added to the
    # query (that would multiply slow searches); they are applied by the researcher to the article contents.
    if keyword: url=_search_url(keyword)
    elif loc in REGIONS: url=BASE+'events/tag/'+REGIONS[loc]+'/'
    elif loc: url=_search_url(loc)
    else: url=BASE
    try:
        soup=_page(url,trace,SEARCH_READ_TIMEOUT if '?s=' in url else PAGE_READ_TIMEOUT)
    except Exception as e:
        if _connection_problem(e): _DOWN_UNTIL=time.monotonic()+COOLDOWN_SECONDS
        return out('error',errors=[f'Search page not fetched: {_sanitize(e)}'])
    candidates=_listing(soup)       # newest first, as the site orders them
    selected=[]; errors=[]; fetched=0
    # Broad discovery: prioritize attendable-event candidates, without hiding mixed article types.
    # Exact named keywords keep the site's original order.
    ranked=candidates
    if not keyword and event_type != 'merchandise':
        def rank(c):
            p=c['period']; t=c['listing'][:350]
            overlap=bool(p and p[1]>=start.isoformat() and (not end or p[0]<=end.isoformat()))
            physical=bool(re.search(r'コラボカフェ|カフェ|ポップアップ|POP[ -]?UP|展示|展覧会|開催|フェア',t,re.I))
            online=bool(re.search(r'通販|予約受付|グッズ.{0,20}(?:発売|再販)|一般発売|事後通販',t))
            return 0 if overlap and physical else 1 if overlap else 2 if physical and not online and not p else 3 if not online and not p else 4
        ranked=sorted(candidates,key=rank)
    for c in ranked[:max_results]:
        t=c['listing']; p=c['period']
        try:
            html=_page(c['url'],trace,PAGE_READ_TIMEOUT); fetched+=1
            item=_extract(html,c['url'])
            text=t+' '+item['title_ja']+' '+item['article_text_ja']+' '+' '.join(item['evidence_ja'])
            item['listing_period']=p
            item['listing_excerpt']=t[:500]
            item['keyword_match_hint']=('not_requested' if not keyword else 'mentioned' if keyword.casefold() in text.casefold() else 'unverified')
            item['location_match_hint']=('not_requested' if not loc else 'mentioned' if loc in text else 'unverified')
            item['date_overlap_hint']=('unknown' if not p else 'overlaps_listing_period' if p[1]>=start.isoformat() and (not end or p[0]<=end.isoformat()) else 'outside_listing_period')
            selected.append(item)
        except Exception as e:
            errors.append(f"Article not fetched/parsed: {c['url']}: {_sanitize(e)}")
            if _connection_problem(e):
                _DOWN_UNTIL=time.monotonic()+COOLDOWN_SECONDS; break      # do not keep hammering a failing site
    status='ok' if selected and not errors else 'partial' if selected else 'error' if errors else 'no_matches_in_scanned_pages'
    return out(status,search_pages_fetched=1,candidate_articles_found=len(candidates),articles_fetched=fetched,articles_parsed=len(selected),
        candidates=[{'url':c['url'],'listing':c['listing'][:200],'period':c['period']} for c in candidates],articles=selected,errors=errors,
        status_meaning='ok/partial: articles returned; no_matches_in_scanned_pages: search page fetched but it lists no articles (the keyword itself matched nothing); error: connection/HTTP/parsing failure, NOT evidence the event does not exist.',
        limitations=['Only the first page of site results is read, and a bounded number of articles are opened; all candidate titles are listed. Broad discovery prioritizes likely attendable events; named searches preserve site order. Not exhaustive; future events may not be announced.',
        'Mixed article types are returned without category, location or date exclusion. Hints are not verified matches; the researcher filters using venue-level article evidence.',
        'Article links are extracted, not opened; reservation slots and social account ownership are not verified.',
        'Article text is bounded; inspect both article_text_ja and evidence_ja. Absence of a rule does not imply free entry.'])


@function_tool
def search_collabo_cafe(location: str = '', start_date: str = '', end_date: str = '', keyword: str = '', max_results: int = 6, event_type: str = 'any') -> str:
    """Search Collabo Cafe (collabo-cafe.com) once for a keyword and return the first candidate articles in full. Covers events, cafes, pop-up shops, exhibitions and merchandise; the researcher decides relevance.

    Call ONCE per keyword, with the keyword only. The site's search is slow (about 12 s). Location and dates are NOT added to the search; they are optional hints and the researcher filters the returned article contents by location, dates and event type. Do not repeat the same keyword for different places.
    The result lists every candidate title (candidates) and opens the first max_results articles. Check status and the diagnostic fields (attempted_urls, successful_urls, failed_urls, search_pages_fetched, candidate_articles_found, articles_fetched, articles_parsed, errors) to see which stage failed.

    Args:
        location: Optional hint only (e.g. 池袋); does not change the search. Leave empty when a keyword is given.
        start_date: Optional ISO YYYY-MM-DD hint for overlap flags; empty means today in Japan.
        end_date: Optional ISO YYYY-MM-DD inclusive hint.
        keyword: The user's original Japanese keyword exactly as provided (even unknown abbreviations); empty only to browse by location.
        max_results: Number of candidate articles to open, 1 to 8 (default 6).
        event_type: Legacy hint ('any' or 'cafe'); does not filter articles.
    """
    try:
        if event_type not in ('any','cafe'): raise ValueError("event_type must be 'any' or 'cafe'")
        result=_search(location,start_date,end_date,keyword,max_results,event_type)
    except Exception as e: result={'status':'error','message':f'{type(e).__name__}: {e}','articles':[]}
    return json.dumps(result,ensure_ascii=False)
