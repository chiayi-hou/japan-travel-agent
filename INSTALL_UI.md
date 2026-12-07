# Japan travel workspace — update guide

## Install

Stop the running app. Back up or commit your current project first. Copy the contents of this archive into the existing `japan-travel-agent` project root (not into a nested `travel_ui_update` directory). Replace `app.py` and `index.html`; add `travel_context.py`, `instructions.py`, `schemas.py`, `static/`, and `test_ui_contract.py`. Keep your existing `tools/`, `data/`, `scripts/`, `.env`, deployment settings and database. The enclosed `pyproject.toml` is your supplied file with `python-dotenv` explicitly declared; if you have since edited yours, merge that dependency rather than overwrite your changes.

```bash
uv add python-dotenv
uv sync
uv run python test_ui_contract.py
uv run python app.py
```

Visit http://localhost:8000. Existing conversation IDs and prior browser state are not automatically migrated into the new UI. Your original SQLite session database is not deleted by installing the update.

## Test cheaply first

Keep `HOTEL_MODE=mock`, `FLIGHT_MODE=mock`, and `WEB_SEARCH_MODE=mock` in `.env` until ready for limited live integration tests. The main Vertex model still uses real tokens; weather and SQL tools retain their original behavior. The mock web tool does not provide real grounded answers. The hotel fixture only supports the original sample input. Don't interpret mock outputs as live data.

Try these prompts in the UI (set trip context in onboarding first):

1. `Hello, what can you help me with?` — chat only, no unnecessary tools.
2. `Which months historically have lower accommodation prices in Japan? Show a chart for 2023–2025.` — SQL and chart.
3. `Compare Tokyo in April and May for crowds and weather.` — relevant SQL and weather data.
4. `Show a calendar of public holidays in May 2027 and mark my concert date.` — calendar with actual dates and unknowns.
5. `Summarize your findings in one sentence.` — prior workspace stays intact.
6. `Add Sunshine City Prince Hotel to my Nice to Have list.` — confirmation before saving a proposed edit.
7. `Compare two or three possible travel plans based on my priorities; do not search live prices yet.` — meaningful plans, no invented costs.

Open Activity to inspect calls, arguments and returned results. If the provider rejects structured outputs or function calling, check the server log and share the error before changing the model or retrying paid calls.

## Architecture

- `travel_context.py`: editable trip data, rank ties or 0–100 importance scores.
- `instructions.py`: your existing tool policies plus dynamic saved context, planning rules, and explicit output contract.
- `schemas.py`: typed Pydantic response schema; no model-generated HTML required for workspace.
- `app.py`: existing 10 tools, dynamic instructions, `Runner.run(..., context=...)`, structured output, session and tool hooks, static routes.
- `static/app.js` and `static/styles.css`: UI controls and rendering.

The browser is the authoritative store for current editable trip context and sends it on each chat request. `SQLiteSession` retains the conversation server-side. The Activity log and raw grounding evidence are held in the current page only; basic chat and workspace state are saved locally. No automatic search is triggered by saving edits. Old analysis is marked when the saved context changes. Model-proposed context edits require confirmation. A score indicates importance, not a computed utility weight.

## Known limitations / deployment

- Offline schema checks, mock-browser interactions, and FastAPI route tests using SDK/tool doubles were run. The real Agents SDK, Vertex Gemini structured-output integration, and live API responses were not available in the build environment and need local testing.
- Actual Cloud Run filesystem/session/cache persistence remains instance-local and ephemeral. This is a desktop class-project prototype, not a multi-user authenticated service. Restrict access before deploying with paid API credentials; browser-local state is not suitable for sensitive booking details. Do not commit `.env`, session databases, or caches.
- Ensure your container build includes the new Python modules and `static/`; check the existing Dockerfile/CD configuration. The app reads the existing generated DuckDB and JSON mappings; do not rebuild them just to update the UI.
- Search grounding evidence and the provider-supplied suggestions are rendered next to the chat response in a sandboxed frame; live display and provider terms must be checked before public deployment. Raw evidence is not saved by the browser. The existing server SQLite conversation history is retained as before.
- The schema provides a simple single-series bar chart and month calendar with one displayed value per date plus details, rather than a full interactive multi-metric plotting system. No railway graph or airport-bus database was added. No mobile layout was added.
