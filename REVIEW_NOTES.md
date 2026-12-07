# Review and stability patch

This is a source-only snapshot of the uploaded project, not a new application. Keep your original `.env`, `data/` and Git history locally. The uploaded archive did not include the root `data/` directory, so the database and mappings must be supplied from your local project. No credentials, conversation database, dependency installations, or caches are included in this ZIP.

## Run

1. Back up the existing project. Extract this archive into a separate directory.
2. Copy your own `.env` and existing `data/` directory into the extracted project. Check the environment file is not committed. If retaining old conversations, copy `conversations.db` only while the old server is stopped; a new database is recommended for the first test.
3. From the extracted project root, run `uv sync --locked`, then `uv run python app.py`.
4. Test in mock mode first where supported. Then test live mode with your own API credentials. No live calls were made during this review.

To overlay on the original repository instead, copy the reviewed source files into the backed-up original folder, preserving `.git`, `.env` and `data/`. Remove these three superseded files only after copying the new version:

- `runtime/research_gate.py` (merged into `runtime/followup.py`)
- `runtime/weather_calendar.py` (merged into `runtime/records.py`)
- `tools/text2sql-backup.py` (unreferenced backup)

## Main changes

- Internal tool JSON is kept complete and redacted. Activity previews remain capped; the display cap must not corrupt structured record parsing.
- Activity researchers return an EVENT_RECORDS JSON array with verbatim source evidence. Python checks source article identity, date text, venue evidence, date overlap and supported links. Validated dates become calendar ranges; unverified dates remain undated. Semantic classification still depends on the researcher, and the syntactic checks do not independently prove every article claim.
- Flights/hotels use existing validated record builders. Events, forecast days, and flight/hotel search coverage are published after each researcher completes, using existing SSE. Completed records are persisted separately from the model's prose in the session database. The final Writer is no longer required for these factual displays. Historical narrative blocks and recommendations still depend on synthesis.
- A Writer failure keeps available factual research and reports the failed phase. Pure event research with structured event output can skip Writer. Display-repair requests reuse existing evidence without model or external tool calls. Old chat summaries alone cannot restore verified missing event records; a new search is needed once if those records were never saved.
- Collabo Cafe broad discovery prioritizes likely in-person event articles; named searches retain exact keyword behavior. Reduced redundant article/merchandise context. Live scraper behavior must be checked locally.
- Removed duplicated definitions in context_panel.py, unused historical_records helper, and unreferenced Text2SQL backup. Merged related routing and calendar helpers without collapsing distinct runtime responsibilities.
- Per-request caps are configurable (defaults preserve the uploaded version): TRAVEL_FLIGHT_DETAIL_LIMIT=4, TRAVEL_FLIGHT_CALENDAR_LIMIT=3, TRAVEL_HOTEL_LIMIT=4, TRAVEL_WEB_LIMIT=5, TRAVEL_COLLABO_LIMIT=8, TRAVEL_HOTEL_PER_WINDOW=2, TRAVEL_MAX_TOOL_CALLS=30, TRAVEL_MAX_TOOL_CALLS_PER_RESEARCHER=10. Existing provider limits remain separate. Restart after changing .env.
- Missing historical database or mappings now return an explicit tool error instead of preventing app startup.

## Runtime files retained

- research_state.py: budgets, deduplication, limits, state
- followup.py: intent and prior-result routing (includes former research_gate)
- records.py: normalized records, event validation, forecast projection, session evidence
- findings.py: compact researcher findings for Lead/Writer
- search_coverage.py: records actual searches and missing coverage
- planner.py: date-pair candidates
- trip_costs.py: cost arithmetic and evidence checks
- output_guard.py: structured-output and calendar mutation safeguards
- progress_hooks.py: tool/agent lifecycle capture
- context_panel.py: per-agent context and redaction
- metrics.py: token/latency metrics
- diagnostics.py: registered-tool diagnostics
- __init__.py: package marker

## Verification

Actually run here: compileall, test_ui_contract.py, five tests in test_runtime_stability.py, and 21 frontend jsdom tests (including streamed events surviving Writer failure). No external API calls. The full SDK-dependent Python suite, live scraper, real browser and Cloud Run integration were not executed because the compatible SDK/dependencies and local database are unavailable in this environment.

Suggested local checks:

```
uv run python test_runtime_stability.py
uv run python test_ui_contract.py
uv run python test_routing.py
uv run python test_agent_flow.py
uv run python test_booking_flow.py
uv run python test_records.py
uv run python test_orchestration.py
cd tests_frontend && npm ci && npm test
```

Then search for anime events once, verify actual article evidence and calendar entries, ask `I did not see the list of events on the calendar`, and confirm no new external calls. Test one flight/hotel comparison and check all returned valid records and source provenance.

Remaining limitations: exact original timeout cause is not established; phase logging helps diagnose the next run. This patch does not establish live search accuracy, final hotel price basis/availability, or complete itinerary cost correctness. Existing recommendations/cost logic has not been fully audited for every possible route, city, and currency. The original project README and installation guide are retained for reference; use these review notes for this patch.
