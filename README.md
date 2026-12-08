# Japan Travel Decision Agent

**IEOR 4570 – Agentic AI for Data Science | Final Project**

**Deployed agent:** https://japan-travel-agent-git-828235103430.europe-west1.run.app/

## Project Overview

Planning a trip to Japan often involves switching between multiple websites to compare travel dates, weather, hotel prices, flights, transportation, public holidays, and local events. Even after collecting this information, it can be difficult to decide which option best fits an individual's preferences.

The Japan Travel Decision Agent helps users gather and compare these pieces of information in one place. Instead of automatically generating a fixed daily itinerary, the agent focuses on travel decisions and explains the trade-offs between different options. Users can specify hard constraints and flexible preferences in natural language, including conditions under which they are willing to compromise. They can then refine their plans through a conversation without having to repeat their trip details every time.

The system combines historical Japanese accommodation statistics and public holiday data with weather information, live flight and hotel searches, Google Search, and Japanese anime collaboration event listings. A Lead Agent coordinates specialized research agents, and a Writer organizes the findings into a conversational response and structured Workspace content. The user remains responsible for the final decision and any actual bookings.

## How to Use the Website

### 1. Set up your trip

Open the deployed website and complete the initial trip setup. Enter your departure city or airport, destination, available travel dates, and number of travelers. The dates can be a fixed travel period or a flexible window within which you want to travel.

You can also provide the following information during setup:

| Field | Purpose |
| --- | --- |
| Must Follow | Non-negotiable requirements, such as a concert date, a maximum budget, a required trip length, or a fixed return date. |
| Nice to Have | Flexible preferences and trade-offs, such as avoiding rain, preferring direct flights, or accepting a hotel change if the savings are significant. |
| Confirmed Bookings | Flights, hotels, or activities you have already booked. Do not enter private booking confirmation numbers. |
| Existing Plans | Tentative activities, places you want to visit, or other plans you have already made. |

Continue through the setup and select **Start planning** to enter the main page. Saving the trip context does not automatically start a research request.

### 2. Trip Context (left sidebar)

The left sidebar displays the saved information about your trip. Click the pencil icon next to the trip name to edit the departure city, destination, travel window, or traveler count. Click any of the context categories to edit its contents, including preferences you previously entered. Select **Save changes** to keep your updates.

You do not need to assign numerical scores or rankings to your preferences. For example, you can say that you prefer staying in one hotel unless changing hotels saves a certain amount, or that you are willing to pay more for a more convenient flight.

You can also state a new preference in the chat. When the agent proposes a trip context update, review it and select **Apply changes** or **Dismiss**. This allows you to control what is saved for future requests.

### 3. Decision Workspace (center panel)

The Workspace displays the research results and travel options. Different sections appear depending on the information you request; not every answer needs to create a new table or chart.

| Section | What you can do |
| --- | --- |
| Calendar | View travel dates, personal plans, public holidays, announced activities, available forecasts, and flight search coverage. Use the arrows to navigate between months and click a date to view its details. |
| Recommended Travel Options | Compare suggested travel arrangements, their benefits, compromises, known costs, and missing information. Earlier proposals may remain available but are marked as outdated. |
| Flight Results | Examine retrieved flight options, departure and arrival times, airports, stops, durations, fares, and retrieval times. Sort the results or enable the nonstop-only filter. Outbound reference quotes and selected round-trip prices are distinguished. |
| Hotel Results | View retrieved properties, locations, stay dates, prices when available, ratings, source links, and price or availability limitations. Click a hotel name to visit its source listing. |
| Airport Transportation | Review researched airport buses, railway connections, or hotel access information when requested. |
| Weather Forecast | View available forecast information for dates within the forecast coverage window. |
| Announced Events | View researched events, dates, venues, and available article, reservation, social media, or official website links. |
| Search Coverage | Inspect which flight and hotel searches were attempted, which returned prices, and which were unsuccessful or blocked by budget limits. |
| Historical Insights | Explore historical weather, accommodation demand, occupancy rates, and nationwide accommodation price trends through tables and charts. Historical data is separate from live quotes and forecasts. |

You can expand or collapse sections using their headings. To declutter the Workspace, hover over a dismissible table or research section and click the **×** button. This hides the displayed content rather than deleting the underlying research evidence. Use the restore control to bring hidden sections back.

The calendar is also interactive through the chat. For example, ask the agent to add a concert, record your travel dates, or remove an existing personal event. User-provided plans are not the same as externally verified events. Review any calendar changes, and use the undo control when available if a change is not what you intended.

### 4. Travel Assistant (right panel)

Use the chat to ask questions, compare options, refine your preferences, or update your plans. Press Enter to send a message and Shift+Enter to insert a new line.

You can ask follow-up questions such as “How about the weather during that period?” or “Are these prices estimates?” without restating the entire trip. The agent can use saved context and existing research when relevant. If you only want the previous results summarized, explicitly say that no new search is needed.

Simple answers may appear only in the chat, while more detailed comparisons may also update the Workspace. Google Search evidence and source links may appear with the assistant's response.

### 5. Activity tab (top navigation)

Select **Activity** to inspect how the system handles a request. The developer view provides agent contexts and run metrics, including research phases, model calls, token usage, research rounds, tool calls, and budget-related information when available. Depending on the displayed activity controls, you can also inspect task assignments and tool results.

This is useful for observing the Lead Agent's delegation decisions, the specialized agents' work, and the Writer's final synthesis. Select **Workspace** to return to the travel planning interface.

### 6. Saved information and New trip

Trip context, chat messages, and Workspace records are saved locally in the browser. The backend also maintains session-specific conversation and research evidence. Refreshing the page in the same browser generally preserves the saved trip, but raw activity logs and Google Search evidence are not fully retained in browser storage. Server-side session data is not guaranteed to survive a Cloud Run instance restart.

Select **New trip** in the top-right corner and confirm to clear the current trip and start a new session. This does not reset external API quotas.

## TA Testing Steps

### Initial setup

1. Open the deployed agent using the link at the top of this README. If a previous trip is displayed, select **New trip**.
2. Enter the following information in the trip setup form:

| Field | Value |
| --- | --- |
| Departure city / airport | Taipei |
| Destination(s) | Tokyo |
| Travel dates / flexible window | December 25, 2026 to January 17, 2027 |
| Travelers | 1 adult |

3. Enter the following text in **Must Follow**:

```text
I want a 5-7 days trip. If the flight arrive in afternoon, then 6-7 days; if arrive in before noon, then 5 days is enough.
```

4. Enter the following text in **Nice to Have**:

```text
I am willing to pay slightly more for better weather and a lower chance of rain.
I prefer early arrivals and late departures, even if the flights are slightly more expensive.
I prefer staying at the same hotel unless switching hotels saves more than NT$3,000.
```

5. Leave Confirmed Bookings and Existing Plans empty for this walkthrough. Continue through the setup and click **Start planning**.

*(These are the travel dates and preferences I used for my own testing and reflect my personal travel needs. Feel free to try other dates, destinations, or preferences that better fit your interests. If you follow the walkthrough below, keep the example dates so that the later prompts remain consistent.)*

The three tasks below are designed to demonstrate the main features without requiring SerpApi flight searches or Apify hotel price searches. They can be completed in the same conversation, in order. Live results and model responses may vary, so the examples are not exact-answer requirements.

### Task 1: Choose a travel period using historical data

**Goal:** Compare possible travel periods using historical tourism demand, accommodation prices, public holidays, and weather.

**Step 1.** Send:

```text
Given my flexible time period, based on historical accommodation statistics and public holidays, when would be a good time to travel to avoid too many tourists or public holidays?
```

**What you should see:** The agent should use the saved flexible window and trip length requirements to suggest feasible travel periods. It should distinguish historical accommodation demand from exact daily crowd levels. In Activity, look for the Conditions Agent and Text2SQL research.

In my December 7, 2026 test, the agent suggested January 12–17, 2027 and December 25–30, 2026 as candidate periods. The January period follows the Coming of Age Day holiday weekend. These are candidate recommendations, not a verified ranking of daily crowd levels. The original test also included Google Search research on year-end closures.

**Step 2.** Send:

```text
Historically, how do accommodation prices and room occupancy rates compare between December and January? Please use historical data only and visualize the comparison using charts or a table.
```

**What you should see:** Historical Insights should contain a comparison of nationwide monthly accommodation price indices and Tokyo accommodation statistics, with the data period and relevant limitations. No live hotel quotes are needed for this question.

Example figures displayed during my original test (2023–2025 reference period; monthly data):

| Metric | December | January |
| --- | ---: | ---: |
| National accommodation CPI | 157.3 | 133.9 |
| Relative price index | 104.4 | 88.3 |
| Tokyo room occupancy rate (reported range) | 76.6–78.2% | 61.9–71.1% |
| Tokyo guest nights (reported range) | 9.8–10.2 million | 7.0–8.5 million |

These are example values from the earlier agent output, not independently recalculated figures. Monthly data cannot distinguish prices or demand in late December from other dates in December, or early January from other dates in January. The price index is nationwide, not Tokyo-specific.

**Step 3.** Send:

```text
How does the historical weather compare between December 25-30, 2026 and January 12-17, 2027 in Tokyo?
```

**What you should see:** Historical weather statistics for the requested periods, such as temperature and precipitation frequency, and a discussion of the trade-offs. These are historical observations, not forecasts. The agent should not assume that a future trip will experience the historical average weather.

### Task 2: Refine your trip and research airport transportation

**Goal:** Demonstrate context-aware planning, calendar updates, transportation research, and editable preferences.

**Step 1.** Send:

```text
Okay, then let's plan our trip for December 25-30, 2026. Can you add this to my plan?
```

**What you should see:** A trip entry covering December 25–30 on the Calendar, with the travel dates also reflected in the plan or proposed context update. Apply the update if prompted. No external research is necessary just to record these dates.

My original test successfully added the Tokyo trip to the Calendar. The agent noted that reservations and transportation had not yet been verified.

**Step 2.** Send:

```text
Can you help me find some hotels that have a direct bus from the airport? It would be better if they are in Ikebukuro, but any other place is fine as well. Please research airport transportation only; do not search hotel prices or availability.
```

**What you should see:** A grounded transportation answer with candidate hotels or nearby bus terminals, relevant airports, and source links. The agent should distinguish a bus stopping at the hotel from one stopping at a nearby station or terminal, and indicate whether the schedule for your dates has been verified. This request should not need Apify hotel price searches.

My original research identified Hotel Metropolitan Tokyo Ikebukuro and Sunshine City Prince Hotel / Sunshine City Bus Terminal as candidates for airport limousine bus access. The original Writer timed out after the research stage, so these are examples of retrieved research findings rather than a successfully completed final recommendation. Actual service, direction, and schedule should be checked against the operator's information.

**Step 3.** Send:

```text
I prefer staying in Ikebukuro, but I am willing to stay elsewhere if airport transportation is more convenient. Please save this preference.
```

Review the suggested context change and click **Apply changes** if shown. Open **Nice to Have** in the left sidebar and check that the new preference has been included without removing the previous preferences. You can also edit or remove it manually and save the changes.

**What you should see:** An updated preference that the agent can use in future requests. No new price comparison is required for this step.

### Task 3: Discover personalized activities and explore the Calendar

**Goal:** Demonstrate specialized anime event research, source-supported event dates, and Calendar integration.

**Step 1.** With the December 25–30 trip still saved, send:

```text
During my trip, are there any ちいかわ pop-up stores, events or activities?
```

**What you should see:** The Activity Agent searches Collabo Cafe using the supplied Japanese keyword. Relevant in-person events that pass source validation should appear in Announced Events. Events with supported dates should also appear on the Calendar.

Example result from my December 7, 2026 test:

- Event: Chiikawa Pocket POP UP STORE in Seibu Ikebukuro Main Store
- Venue: 西武池袋本店 (Tokyo/Ikebukuro)
- Announced period: December 19, 2026 – January 17, 2027
- Available links in the test: event article, reservation, two X/Twitter links, and official website.

The agent reported one relevant event record with source-supported dates. It also explained that reservation availability was not verified and that the search was not exhaustive. Event listings may change, and an empty result does not mean that no events exist.

**Step 2.** Click December 25 or another date within the trip on the Calendar. Inspect the overlapping trip entry and event. Open a relevant source or reservation link from the event details if desired.

**Step 3.** Send:

```text
Please add my concert on December 29, 2026 to my calendar. No research is needed.
```

**What you should see:** A personal concert entry on December 29 alongside the trip and any overlapping researched event. This is a user-provided plan, not a verified event listing. You can subsequently ask the agent to remove the personal concert entry or use the undo control if available.

## Other Functions / Tasks to Test

These are additional exploration options rather than required grading steps.

### Additional tasks without flight or hotel price APIs

| Function | Example prompt or action | Expected behavior |
| --- | --- | --- |
| Historical weather for a fixed trip | How would the weather be like during my trip? | Use the saved dates and destination to return historical temperature and precipitation statistics. In my original test, the agent reported an average high of 10.6°C and low of 1.4°C for December 25–30 in Tokyo. |
| Forecast availability | Is the weather prediction report for my trip available, or is it not out yet? | Explain whether the dates are within the available forecast window; do not substitute historical statistics for an unavailable forecast. |
| Regional historical comparison | Compare historical accommodation demand and room occupancy in Tokyo and Osaka in December. Please visualize the results. | Compare prefecture-level monthly statistics; do not claim neighborhood-level historical data. |
| Re-display previous results | Can you show me the events you already found without performing a new search? | Reuse saved event records without refreshing external sources. |
| Preference editing | Open Nice to Have, edit a previously entered preference, and save. | Update the saved trip context without initiating research. |
| Workspace cleanup | Hover over a dismissible generated table or section, click ×, then restore it. | Hide and restore display content without deleting the underlying evidence. |
| Writer recovery (if a request times out during writing) | Retry the Writer using the previous research findings. Do not perform any new searches. | With a saved research snapshot for the current trip, retry synthesis without new research. If the evidence is missing or the trip has changed, report the limitation. |

### Optional live flight and hotel research

**Please treat this section as optional.** SerpApi and Apify have limited API quotas. The three main tasks do not require these services. To conserve requests, choose only one of the following live-search examples if you wish to explore this feature. Do not repeatedly refresh searches just to obtain a particular price.

| Function | Example prompt |
| --- | --- |
| Fixed-date flight search | Find nonstop round-trip flights from Taipei to Tokyo for December 25–30, 2026. I prefer arriving in Japan early and leaving Japan late. |
| Flexible-date flight comparison | Compare round-trip flight prices for December 25–30, 2026 and January 12–17, 2027. Use the flight calendar to shortlist dates before detailed searches. |
| Hotel price comparison across dates | Compare live hotel prices in Tokyo for December 25–30, 2026 and January 6–11, 2027. Limit the search to these two stay periods. |
| Hotel price comparison across neighborhoods | Compare hotel prices in Ikebukuro and Shinjuku for December 25–30, 2026. Search up to three hotels per area, with one search per area. |

**What you should see:** Flight or Hotel Results, relevant comparisons, retrieval timestamps, and Search Coverage. Prices and availability depend on the providers, and a search may return no usable price or be blocked by a quota. Neighborhood hotel searches compare retrieved samples, not all hotels in either area.

Example flight results from my original test for December 25–30 included a retrieved round-trip reference fare of USD 368 and selected round-trip return options starting at USD 368. The alternative January period was not fully searched due to a budget restriction. These are not one-way fares or guaranteed current prices.

Example hotel results from my original test:

| Hotel | Dec 25–30 | Jan 6–11 |
| --- | ---: | ---: |
| Super Hotel Premier Tokyo Station Yaesu | 30,400 JPY | 18,050 JPY |
| APA Hotel & Resort Nishi-Shinjuku-Gochome-Eki Tower | 19,170 JPY | 10,710 JPY |

The price basis (per night, person, room, or stay) was not confirmed by the provider, so these figures should not be used as confirmed total accommodation costs.

After a live search, try the follow-up below without making another API request:

```text
Are these prices real-time quotes or estimates? Please explain without searching again.
```

The agent should explain the source, original retrieval status, known price basis, and any limitations rather than refreshing the prices.

## Agentic AI Concepts and Implementation

The project uses the OpenAI Agents SDK with Gemini models through LiteLLM and Vertex AI. The following table maps the implemented concepts to their source files, using the course concept groups. Paths are relative to the repository root.

| Course group | Concept | Implementation and source files |
| --- | --- | --- |
| Tools and Harnesses | Function calling / tools | `tools/text2sql.py`, `tools/weather.py`, `tools/flights.py`, `tools/hotels.py`, `tools/web_search.py`, `tools/collabo_cafe.py`: expose specialized data retrieval functions to the agents. |
| Tools and Harnesses | Structured output | `schemas.py`: defines `TravelOutput`, workspace blocks, travel options, context changes, and calendar changes. `orchestrator.py`: configures the Writer with `AgentOutputSchema`. `static/app.js`: renders the structured output. |
| Tools and Harnesses | Guardrails | `tools/text2sql.py`: SQL input guardrail and read-only database access. `runtime/output_guard.py`: checks event links and calendar changes. `runtime/records.py`: validates event evidence and builds display records from tool results. |
| Tools and Harnesses | RunContext / State | `travel_context.py`: saved trip data and preferences. `runtime/research_state.py`: per-request research state, shared evidence, tool budgets, and termination controls. `orchestrator.py`: passes shared state to specialist agents. |
| Tools and Harnesses | Hooks | `runtime/progress_hooks.py`: SDK hooks for agent and tool activity. `runtime/context_panel.py`: captures model contexts. `app.py`: streams progress to the frontend. |
| Tools and Harnesses | Dynamic instructions | `instructions.py`: role-specific instructions, saved trip context, task profiles, and Writer response modes. `research_agents/specialists.py`: selects relevant tools and instructions for research tasks. `pipeline.py`: chooses Writer modes and context. |
| Text2SQL | Text-to-SQL with schema mappings and categorical value resolution | `tools/text2sql.py`: `read_mappings`, `get_enum_values`, and `run_sql`. `scripts/build_database.py` and `scripts/add_hotel_cpi.py`: prepare the historical database and price index. `instructions.py`: historical query policies and interpretation rules. |
| Text2SQL | Database permissions and query safety | `tools/text2sql.py`: opens DuckDB in read-only mode and constrains SQL execution. The agents retrieve data rather than modifying the database. |
| Text2SQL | Data visualization | `schemas.py`: structured tables and chart fields. `instructions.py`: chart and historical-data interpretation rules. `static/app.js`: renders tables and charts from the Writer's structured results. |
| Multi-Agent | Agent as a tool call / manager pattern | `orchestrator.py`: the Lead Agent calls `dispatch_research`, which invokes specialist agents using `Runner.run`. The Lead delegates research rather than calling every data source directly. |
| Multi-Agent | Parallel fan-out | `orchestrator.py`: executes independent research tasks concurrently using `asyncio.gather`. `runtime/research_state.py`: maintains concurrency limits and shared budgets. |
| Multi-Agent | Routing | `research_agents/routing.py`: validates task ownership and follow-up eligibility. `research_agents/specialists.py`: configures Booking, Conditions, and Activity agents and their tool access. `runtime/followup.py` and `pipeline.py`: route research, plan edits, and existing-evidence requests. |
| Multi-Agent | Deep research workflow | `orchestrator.py`: bounded research rounds, gap-driven follow-up tasks, and termination. `runtime/findings.py`: compacts research findings. `pipeline.py`: combines findings for the tool-free Writer. |
| Memory and Context | Context management / trimming | `pipeline.py`: selects and limits recent conversation exchanges, separates unverified chat history from research evidence, and formats findings. `runtime/followup.py`: identifies when saved evidence or history is relevant. |
| Memory and Context | Session memory and evidence reuse | `app.py`: uses `SQLiteSession`. `runtime/records.py`: saves session evidence and research snapshots. `pipeline.py` and `runtime/followup.py`: reuse stored evidence and support Writer-only retry. `static/app.js`: preserves trip context and Workspace state in browser storage. This is session-specific, not permanent cross-device memory. |

### Supporting engineering features

- **Budget management and caching:** `runtime/research_state.py`, `tools/flights.py`, `tools/hotels.py` limit requests, avoid redundant calls, and reuse cached results when appropriate.
- **Deterministic result processing:** `runtime/records.py`, `runtime/search_coverage.py`, `runtime/trip_costs.py`, and `calendar_extract.py` preserve retrieval metadata, compute supported cost information, and prepare display records without relying entirely on the Writer.
- **Custom runtime observability:** `runtime/progress_hooks.py`, `runtime/context_panel.py`, `runtime/metrics.py`, and `static/context-timeline.js` expose agent contexts, usage, and execution metrics. This is custom instrumentation, not an OpenTelemetry or Langfuse integration.
- **Regression tests:** `test_agent_flow.py`, `test_booking_flow.py`, `test_orchestration.py`, `test_records.py`, `test_routing.py`, `test_runtime_stability.py`, `test_ui_contract.py`, and `tests_frontend/test_ui.mjs` cover aspects of routing, validation, booking behavior, and frontend contracts. These are implementation tests, not a completed gold/silver benchmark evaluation.

## Data Sources and Limitations

| Source | Use and coverage |
| --- | --- |
| Japanese accommodation statistics | Historical monthly prefecture-level accommodation demand and occupancy statistics, 2019–2025. These are proxies for tourism demand, not direct crowd measurements. |
| Japanese accommodation CPI | Nationwide monthly accommodation price trends, 2019–2025. Cannot determine a specific hotel's price or compare historical neighborhood prices. |
| Japanese public holiday records | Public holidays, 1955–2027. Individual business opening hours require separate verification. |
| Open-Meteo | Geocoding, historical weather, and available forecasts. Historical statistics are not future forecasts. |
| SerpApi / Google Flights | Retrieved flight quotes, subject to request quotas, changing prices, and availability. |
| Apify / Jalan | Retrieved hotel listings and price fields. Price basis and continuous stay availability may be unknown. |
| Google Search grounding | Transportation, general travel information, and other relevant current sources. Future schedules may not yet be published. |
| Collabo Cafe | Japanese anime collaboration and pop-up event discovery. Search coverage is incomplete, and event or reservation availability is not guaranteed. |

The agent is a decision-support tool, not a booking platform. It cannot guarantee a globally cheapest option, exact crowd levels, future weather, or the availability of a flight, hotel, or event. It should identify missing evidence rather than invent prices or dates. Requests can also be limited by provider quotas or model timeouts. Where saved research is available, users can ask for a summary or a Writer-only retry without repeating the external searches.
