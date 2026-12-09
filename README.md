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

Research tables and charts accumulate across requests instead of being replaced by each new answer. Existing analyses remain available until you hide them or start a new trip. Identical blocks are not added repeatedly.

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

Trip context, chat messages, and Workspace records are saved locally in the browser. The backend also maintains session-specific conversation and research evidence. Refreshing the page in the same browser generally preserves the saved trip, but Activity provides a request selector for the most recent 20 runs in the current tab, with per-request metrics, tool logs and recorded agent contexts. Raw activity logs and Google Search evidence are not persisted across page reloads. Server-side session data is not guaranteed to survive a Cloud Run instance restart.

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

The following four tasks provide a quick walkthrough of the agent's core features. They are designed to minimize runtime and do not require live flight searches, hotel price searches, or external web research. The tasks can be completed in the same conversation in order.

Additional tasks are provided afterward for those who would like to explore more of the agent's capabilities.

### Task 1: Check public holidays within the travel window

**Goal:** Demonstrate context awareness, research delegation, and Text2SQL.

Send:

```
Are there any Japanese public holidays within my flexible travel period? Please use the local holiday database only.
```

**What you should see:** The agent should use the travel dates saved during the initial setup to identify relevant Japanese public holidays without asking you to enter the dates again.

**Expected result (confirmed in my December 9, 2026 test):**

The agent identified two Japanese public holidays within the saved travel window (December 25, 2026 to January 17, 2027):

| Public holiday | Date |
| --- | --- |
| New Year's Day (元日) | Friday, January 1, 2027 |
| Coming of Age Day (成人の日) | Monday, January 11, 2027 |

Open the Activity tab to inspect the research delegation, SQL queries, and execution metrics.

### Task 2: Compare historical accommodation prices and occupancy rates

**Goal:** Demonstrate historical data analysis, structured output, and Workspace visualization.

Send:

```
Historically, how do accommodation prices and room occupancy rates compare between December and January? Please use historical data only and display the comparison as a table in the Workspace. Do not search for live hotel prices.
```

**What you should see:** A comparison table in Historical Insights showing nationwide historical accommodation price indices and Tokyo room occupancy rates, along with the reference period and relevant data limitations. The Lead delegates to the Conditions Agent, which can call `compare_monthly_accommodation` to execute two parameterized SQL aggregates. The Writer synthesizes the findings; the verified table is projected from the tool results. If the Writer fails after successful research, the verified table can still be shown with an explicit synthesis-failure notice. Activity shows the agent contexts, tool arguments, SQL statements and execution metrics. Other historical questions use general Text2SQL.

**Expected result (confirmed in my December 9, 2026 test):**

The agent reported that December historically has higher hotel demand and accommodation prices than January. A comparison table was successfully displayed in the Workspace. The following values summarize the results from that test:

| Metric (2023–2025 average) | December | January |
| --- | ---: | ---: |
| Tokyo room occupancy rate | 77.13% | 66.43% |
| Nationwide relative accommodation price index | 104.44 | 88.32 |

The default comparison uses the mean of available monthly observations from 2023–2025. The table reports observation counts and leaves missing metrics unavailable.

Monthly accommodation statistics cannot determine exact hotel prices or crowd levels on specific dates. The historical accommodation price index is nationwide rather than Tokyo-specific.

### Task 3: Update trip context and manage the Calendar

**Goal:** Demonstrate context memory, user-controlled updates, and calendar management.

**Step 1.** Send:

```
I prefer staying in Ikebukuro, but I am willing to stay elsewhere if airport transportation is more convenient. Please save this preference. No research is needed.
```

Review the proposed context change and click **Apply changes** if prompted. Open Nice to Have in the left sidebar to check that the new preference has been added without removing existing preferences.

**Step 2.** Send:

```
I have decided to travel from December 25 to December 30, 2026. Please update my travel dates and add this trip to my calendar. No research is needed.
```

Review and apply the proposed changes if prompted.

**Step 3.** Send:

```
Please add my concert on December 29, 2026 to my calendar. No research is needed.
```

**What you should see:** The updated trip context, a trip entry covering December 25–30, and a personal concert entry on December 29 in the Calendar.

**Expected result (confirmed in my December 9, 2026 test):** A personal concert event is successfully added to the Calendar on December 29, 2026. Click that date to inspect the entry. Verify the calendar entry itself rather than relying only on the chat confirmation.

The concert is a user-provided plan rather than an externally verified event. These explicit simple edits use local code instead of a model call; more complex or ambiguous requests still use the Writer.

Refresh the page to observe how the trip context, conversation, and calendar entries are preserved in the same browser.

### Task 4: Make a personalized travel decision using previous research

**Goal:** Demonstrate evidence reuse, context-aware reasoning, and preference-based decision support without additional research calls.

Complete Tasks 1 and 2 in the same session before trying this task. If you completed Task 3, treat the December 25–30 dates and the December 29 concert as tentative examples for this comparison. The agent should not change your saved plan or remove the concert automatically.

Send:

```
Based on the historical accommodation statistics and public holidays you have already collected, would you recommend traveling in late December or mid-January given my saved preferences? Please reuse the existing research without performing any new searches.
```

**What you should see:** A personalized recommendation that combines the previously retrieved holiday dates and accommodation statistics with your saved travel preferences. The agent should explain the trade-offs rather than simply repeat the historical figures.

**Expected result (confirmed in my December 9, 2026 test):** The agent recommended mid-January over late December, reused the historical accommodation figures and holiday information, and summarized the comparison in the Workspace. In this test, the saved travel window was January 11–17, 2027.

Example response from the test:

> I recommend traveling in mid-January over late December. Historical data shows that mid-January is significantly more economical and less crowded, with a nationwide hotel price index of 88.32 (versus 104.44 in December) and Tokyo room occupancy averaging 66.43% (versus 77.13% in December). The main limitation is Coming of Age Day on January 11, 2027, which falls right at the start of your saved travel window (Jan 11-17, 2027) and may cause minor localized weekend crowds. I have summarized the comparison in the workspace.

The figures represent monthly historical averages for 2023–2025, not measurements of mid-January or late December specifically. The recommendation is a qualitative inference, not a guarantee of lower live prices or smaller crowds on particular dates. Weather, flight schedules, and actual room rates have not been compared in this task. The recommendation may vary with saved preferences and plans; a fixed December 29 concert would conflict with a January trip.

Open Activity to check that the agent reused previous research rather than calling new research tools. Model inference may still be used for the recommendation. The previous historical comparison table should remain in the Workspace.

## Other Tasks to Try

The following tasks demonstrate more complete travel decision scenarios. They are optional and may require longer execution times because they involve additional research, external data sources, or multiple research agents.

Feel free to try any of the additional tasks that interest you. Tasks involving real-time flight or hotel pricing may be less stable due to external API limitations, provider errors, response times, and limited quotas. Results may be incomplete or unavailable, but you are still welcome to explore these features.

You can complete these tasks individually rather than following all of them in order. Check that your saved travel dates match the scenario before starting each task.

### Task A: Choose a travel period based on historical data and personal preferences

**Goal:** Demonstrate how the agent combines historical data, public holidays, weather, and user preferences to support travel decisions.

For this task, set the travel window back to December 25, 2026 through January 17, 2027 if you have already completed Task 3.

**Step 1.** Send:

```
Given my flexible travel period and preferred trip length, when would be a good time to travel to avoid peak tourist periods and Japanese public holidays? Please use historical accommodation statistics and the local holiday database only. Do not search for flights or hotel prices.
```

**What you should see:** Suggested travel periods based on historical tourism demand and public holidays, while respecting the saved trip length requirements.

In my December 7, 2026 test, the agent suggested January 12–17, 2027 and December 25–30, 2026 as candidate periods. The January period follows the Coming of Age Day holiday weekend. These are candidate recommendations rather than a verified ranking of daily crowd levels.

**Step 2.** Send:

```
How does the historical weather in Tokyo compare between December 25–30 and January 12–17? Please compare historical temperature and precipitation statistics using a table or chart. Do not search for flights or hotels.
```

**What you should see:** Historical weather statistics for the two periods and a discussion of their differences. Historical weather observations should be clearly distinguished from actual weather forecasts for the upcoming trip.

**Step 3.** Send:

```
Based on the historical accommodation statistics, public holidays, and weather information you have already collected, which travel period would you recommend given my preferences? Please reuse the existing research results without performing new searches.
```

**What you should see:** A recommendation that considers the saved preferences and explains the trade-offs between the candidate periods. The agent should acknowledge any unavailable information rather than claiming that one period is definitively optimal.

### Task B: Research airport transportation and refine hotel preferences

**Goal:** Demonstrate transportation research, grounded information, and preference-based decision support.

**Step 1.** Send:

```
Can you help me find hotels in Ikebukuro that have direct airport limousine bus service from Haneda or Narita Airport? Please research transportation access only. Do not search for hotel prices or room availability.
```

**What you should see:** Candidate hotels with airport bus access, relevant airports, and supporting source links.

The agent should distinguish a bus stopping directly at the hotel from one stopping at a nearby station or bus terminal. It should also indicate whether service for the specific travel dates has been verified.

My original research identified Hotel Metropolitan Tokyo Ikebukuro and Sunshine City Prince Hotel / Sunshine City Bus Terminal as candidates. Actual service, direction, and schedules should be checked against the operator's information.

**Step 2.** Send:

```
Are there also hotels in Shinjuku with direct airport limousine bus access? Please find up to three examples and compare their transportation convenience with the Ikebukuro hotels you already found. Do not search for room rates or availability.
```

**What you should see:** A comparison of airport transportation options in Ikebukuro and Shinjuku, including relevant differences in hotel accessibility.

**Step 3.** Send:

```
Based on the transportation information you already collected and my saved preferences, what are the trade-offs between staying in Ikebukuro and Shinjuku? No additional research is needed.
```

**What you should see:** A personalized comparison based on previously collected evidence and saved preferences, without automatically performing additional hotel or transportation searches.

### Task C: Discover personalized anime events and explore the Calendar

**Goal:** Demonstrate specialized activity research, source-supported event information, and Calendar integration.

For this task, use December 25–30, 2026 as the saved travel period.

**Step 1.** Send:

```
During my trip, are there any ちいかわ pop-up stores, collaboration cafes, or other in-person events in Tokyo? Please use Collabo Cafe as the discovery source.
```

**What you should see:** The Activity Agent searches Collabo Cafe using the supplied Japanese keyword. Relevant events that pass source validation should appear in Announced Events. Events with supported dates should also appear on the Calendar.

Example result from my December 7, 2026 test:

- Event: Chiikawa Pocket POP UP STORE in Seibu Ikebukuro Main Store
- Venue: 西武池袋本店 (Tokyo/Ikebukuro)
- Announced period: December 19, 2026 – January 17, 2027
- Available links in the test: event article, reservation information, X/Twitter posts, and official website.

The agent reported one relevant event record with source-supported dates. Reservation availability was not verified, and the search was not exhaustive. Event listings may change, and an empty result does not necessarily mean that no events exist.

**Step 2.** Click December 25 or another date within the trip on the Calendar. Inspect the overlapping trip entry, personal plans, and any researched events. Open the relevant source or reservation links if available.

**Step 3.** Send:

```
Can you summarize the admission and reservation information for the ちいかわ events you already found? Please reuse the existing research results without performing a new search.
```

**What you should see:** A summary of previously retrieved event information, including reservation requirements and relevant links when available. Information that was not confirmed during the original research should remain unverified.

## Other Functions to Try

The following table provides additional examples for exploring individual functions of the website. These examples are independent of the main testing walkthrough.

| Function | Example prompt or action | Expected behavior |
| --- | --- | --- |
| Historical weather for a fixed trip | What is the weather historically like during my trip? Please use historical weather data only. | Use the saved dates and destination to return historical temperature and precipitation statistics. |
| Forecast availability | Is the weather forecast for my trip available yet? | Explain whether the dates are within the available forecast window. Do not substitute historical statistics for an unavailable forecast. |
| Regional historical comparison | Compare historical accommodation demand and room occupancy rates in Tokyo and Osaka in December using the local database. Please visualize the results in a table. | Compare prefecture-level monthly statistics without claiming neighborhood-level historical data. |
| Historical price trends | Which months are historically more affordable for accommodation in Japan? Please use the historical accommodation price index only. | Analyze nationwide historical accommodation price trends without requesting live hotel quotes. |
| Re-display previous results | Can you show me the events you already found without performing a new search? | Reuse saved event records without refreshing external sources. |
| Research provenance | Where did the accommodation statistics in your previous answer come from? No new research is needed. | Explain the data source, reference period, geographic coverage, and relevant limitations. |
| Preference editing | Open Nice to Have, edit a previously entered preference, and save. | Update the saved trip context without initiating research. |
| Calendar management | Please remove my personal concert entry on December 29 from the calendar. No research is needed. | Remove the specified personal calendar entry without removing unrelated events. |
| Workspace cleanup | Hover over a dismissible generated table or section, click ×, and then restore it. | Hide and restore display content without deleting the underlying research evidence. |
| Activity inspection | Open the Activity tab after completing a research request. | Inspect task assignments, tool calls, model calls, token usage, runtime, and research budget information. |
| Writer recovery | If a request times out during writing, send: Retry the Writer using the previous research findings. Do not perform any new searches. | Retry synthesis using the saved research snapshot when available. Report the limitation if the evidence is missing or the trip has changed. |
| Session persistence | Refresh the page after updating the trip or generating research results. | Observe how the saved trip context, conversation, and Workspace content persist in the same browser. |

## Optional Live Flight and Hotel Research

**Please treat this section as optional.**

Live flight and hotel searches depend on external services with limited API quotas, including SerpApi and Apify. These searches may take longer than the main testing tasks and may occasionally fail because of provider errors, unavailable results, or research budget restrictions.

You are welcome to explore these features, although real-time pricing results may be less stable than the main testing tasks. To conserve API usage, please choose one of the following live-search examples at a time. Do not repeatedly refresh searches just to obtain a particular price.

| Function | Example prompt |
| --- | --- |
| Fixed-date flight search | Find nonstop round-trip flights from Taipei to Tokyo for December 25–30, 2026. I prefer arriving in Japan early and leaving Japan late. Please retrieve both outbound and return options for at least one complete round-trip itinerary before searching additional options. |
| Flexible-date flight search | Find promising round-trip travel dates within my flexible travel window using the flight calendar. Please limit detailed flight searches to at most two date pairs, completing the outbound and return search for one pair before starting another. |
| Flight price comparison across selected dates | Compare nonstop round-trip flight prices for December 25–30, 2026 and January 12–17, 2027. Complete the first round-trip search before starting the second, and only search the second pair if sufficient budget remains. |
| Specific hotel price search | Find room rates for Hotel Metropolitan Tokyo Ikebukuro for December 25–30, 2026 for one adult. Please verify that the result is the Ikebukuro property. |
| Hotel price comparison across dates | Compare live room rates for the same hotel in Ikebukuro for December 25–30, 2026 and January 6–11, 2027. Limit the search to one property and these two stay periods. |
| Hotel price comparison across neighborhoods | Compare hotel prices in Ikebukuro and Shinjuku for December 25–30, 2026. Search up to three hotels per area, with one search per area. |

**What you should see:** Depending on the request and available results, the Workspace may display Flight Results, Hotel Results, price comparisons, retrieval timestamps, and Search Coverage.

The agent should distinguish complete round-trip prices from preliminary outbound selection quotes and should not add two round-trip quotes together. Hotel prices should retain their reported pricing basis, and the agent should verify that a specific property matches the requested hotel and location.

Search Coverage indicates which dates or properties have been searched, which searches failed, and which searches were blocked by research limits. A blocked or failed search does not mean that flights or hotel rooms are unavailable.

Example flight results from my original test for December 25–30 included a retrieved round-trip reference fare of USD 368 and selected round-trip return options starting at USD 368. The alternative January period was not fully searched due to a budget restriction. These are not one-way fares or guaranteed current prices.

All live prices are subject to change. The agent is a decision-support tool and does not purchase flights, reserve hotel rooms, or make other bookings on behalf of the user.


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
| Text2SQL | Text-to-SQL with schema mappings and categorical value resolution | `tools/text2sql.py`: `read_mappings`, `get_enum_values`, `run_sql`, and `compare_monthly_accommodation` (parameterized statistical tool). `scripts/build_database.py` and `scripts/add_hotel_cpi.py`: prepare the historical database and price index. `instructions.py`: historical query policies and interpretation rules. |
| Text2SQL | Database permissions and query safety | `tools/text2sql.py`: opens DuckDB in read-only mode and constrains SQL execution. The agents retrieve data rather than modifying the database. |
| Text2SQL | Data visualization | `schemas.py`: structured tables and chart fields. `instructions.py`: chart and historical-data interpretation rules. `static/app.js`: renders tables and charts from structured results; `runtime/local_statistics.py` projects exact cells from matching verified tool evidence. |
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
