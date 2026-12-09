"""Deterministic post-checks on the Lead's structured output.

- Event links must come from Collabo Cafe tool results or the user's own message.
- If event discovery returned no articles, do not replace the workspace with an
  investigation report; the reply (a clarification) stays in chat only.
"""
import json
import re
from datetime import date
from schemas import TravelOutput

_URL = re.compile(r'https?://[^\s"\'\\<>)\]]+')

def _norm(url):
    return (url or '').strip().rstrip('/').lower()

def _http(url):
    return bool(re.match(r'^https?://[^\s]+$', url or '', re.I))

def collabo_results(hooks):
    out = []
    for call in hooks.tool_calls:
        if call.get('name') == 'search_collabo_cafe':
            try: out.append(json.loads(call.get('result') or '{}'))
            except (ValueError, TypeError): out.append({})
    return out

def allowed_urls(hooks, user_message=''):
    urls = set()
    for call in hooks.tool_calls:
        if call.get('name') == 'search_collabo_cafe':
            urls.update(_norm(u) for u in _URL.findall(call.get('result') or ''))
    urls.update(_norm(u) for u in _URL.findall(user_message or ''))
    return urls

def _keep(url, allowed):
    return url if _http(url) and _norm(url) in allowed else ''

def sanitize_event_links(output: TravelOutput, allowed):
    for block in output.blocks:
        for e in block.event_ranges:
            e.article_url = _keep(e.article_url, allowed)
            e.reservation_url = _keep(e.reservation_url, allowed)
            e.official_url = _keep(e.official_url, allowed)
            e.twitter_urls = [u for u in e.twitter_urls if _keep(u, allowed)]
            e.sources = [s for s in e.sources if _keep(s.url, allowed)]
    return output

_DELETE_CUE = re.compile(r'delete|remove|clear|erase|drop|get rid|take (?:it|them) off|刪|删|移除|拿掉|去掉|取消|消して|削除|外して', re.I)

def _iso(v):
    try: date.fromisoformat(v or ''); return True
    except ValueError: return False

def validate_calendar_changes(output: TravelOutput, calendar, user_message=''):
    """Keep only well-formed adds, and removals that the user asked for and that name real calendar ids."""
    known = {c.get('id') for c in (calendar or [])}
    keep, adds = [], 0
    for ch in output.calendar_changes:
        if ch.action == 'add':
            ch.title = ch.title.strip()[:200]
            if not ch.title or not _iso(ch.start_date) or adds >= 20: continue
            if not _iso(ch.end_date) or ch.end_date < ch.start_date: ch.end_date = ch.start_date
            adds += 1; keep.append(ch)
        else:
            if not _DELETE_CUE.search(user_message or ''): continue        # never delete on the model's own initiative
            ch.ids = [i for i in dict.fromkeys(ch.ids) if i in known]
            if ch.ids: keep.append(ch)
    output.calendar_changes = keep
    return output

def guard_output(output: TravelOutput, hooks, user_message='', calendar=None):
    validate_calendar_changes(output, calendar, user_message)
    # A prose claim is not a state mutation. Never report a successful explicit
    # calendar edit if the model omitted its structured action or it was rejected.
    explicit_calendar = re.search(r'\b(?:add|put|schedule|remove|delete|update|change)\b[^.!?\n]{0,140}\bcalendar\b|(?:加|放|新增|刪除|移除|修改).{0,25}(?:行事曆|日曆)', user_message or '', re.I)
    claimed_edit = re.search(r'\b(?:added|scheduled|removed|deleted|updated|saved|recorded)\b|已(?:新增|加入|移除|刪除|更新)', output.reply or '', re.I)
    already_present = re.search(r'\balready on your calendar\b|已在.*行事曆', output.reply or '', re.I)
    if explicit_calendar and claimed_edit and not output.calendar_changes and not already_present:
        output.reply = 'I could not produce a valid calendar update. Nothing was changed on the calendar. Please specify the event name and date (including year), or the exact item to remove.'
    # The frontend only absorbs blocks when workspace_action is replace.
    output.workspace_action = 'replace' if output.blocks else 'keep'
    runs = collabo_results(hooks)
    if runs:
        sanitize_event_links(output, allowed_urls(hooks, user_message))
        found_articles = any(r.get('articles') for r in runs)
        if not found_articles:
            # Nothing was found (no match, error or budget): keep the existing workspace; ask in chat.
            source_names = {c.get('name') for c in hooks.tool_calls} - {'dispatch_research'}
            output.blocks = [] if source_names == {'search_collabo_cafe'} else [b for b in output.blocks if not (b.subsection == 'events' or b.event_ranges)]
            if not output.blocks:
                output.workspace_action = 'keep'
    return output
