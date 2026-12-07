"""LIVE standalone probe of tools/collabo_cafe.py (no LLM, no agents). A few polite requests to collabo-cafe.com.
Run: uv run python scripts/collabo_probe.py [keyword ...]   (default: スパリク ブルーロック にじさんじ)
Prints each stage's diagnostics, every HTTP request, and the retrieved article titles, URLs and text."""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tools.collabo_cafe as cc

def main(keywords):
    for kw in keywords:
        r = cc._search(keyword=kw, max_results=int(os.getenv('PROBE_ARTICLES', '3')))
        print('=' * 78); print('KEYWORD', kw, '| status:', r['status'])
        for k in ('search_pages_fetched', 'candidate_articles_found', 'articles_fetched', 'articles_parsed'): print(f'  {k}: {r[k]}')
        print('  errors:', r['errors'])
        print('  HTTP requests:')
        for q in r['requests']: print(f"    {q['status']} {q['elapsed_ms']:>6} ms {q['bytes']:>8} B  {q['url']}" + (f"  redirect={q['redirect']}" if q['redirect'] else '') + (f"  ERROR={q['error']}" if q['error'] else ''))
        print('  candidates:', len(r['candidates']))
        for c in r['candidates'][:6]: print('    -', c['url'], '|', c['listing'][:60])
        for a in r['articles']:
            print('  ARTICLE:', a['title_ja']); print('    url:', a['article_url']); print('    keyword_hint:', a['keyword_match_hint'], '| listing_period:', a['listing_period'])
            print('    text:', a['article_text_ja'][:400].replace('\n', ' / '))
            print('    evidence lines:', len(a['evidence_ja']), '| links:', [(l['kind'], l['url']) for l in a['links'][:3]])

if __name__ == '__main__':
    main(sys.argv[1:] or ['スパリク', 'ブルーロック', 'にじさんじ'])
