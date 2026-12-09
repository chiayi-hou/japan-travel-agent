## User Story:
As a traveler who likes to make very specific everyday plans, I want to find the best time to travel based on my personal needs and preferences, so that I can enrich my daily travel experiences and make the most of my time, money, and effort.<br> 
Making travel plans often requires many trade-offs, such as budget vs. travel quality, trip duration vs. total expenses, or crowd avoidance vs. travel date flexibility. For example, if a pop-up event is held two days before the planned travel period, what is the cost to attend? If your preferred hotel is unavailable for one of the nights during the trip, what are some alternative options? Is it more worthwhile to switch rooms mid-stay or just stay at a different hotel altogether?<br> 
Gathering information to evaluate all these trade-offs and exploring alternative plans could take considerable time and make pre-trip planning extremely exhausting. This [travel planning agent] helps users gather scattered, complex information from various sources, organize available options based on their preferences, and make preliminary decisions.<br> 


## Design:
I used a hierarchical multi-agent architecture for this travel-planning agent, comprising a Lead Agent, 3 Research Agents, and a Writer Agent. Each research agent is responsible for one specific area of trip planning: conditions, booking, and activities. The Lead Agent will read in information and decide which tasks to pass to the appropriate research agent. 
-	Condition Agent: responsible for research related to historical accommodation statistics, accommodation price trends, national holidays, weather information, and transportation information. This agent helps narrow down the travel period based on users’ preferences when a wide range of flexible travel times is provided. Another goal of this agent is to reduce Booking API calls; if users want to travel on a budget, it can suggest low-price periods before the Booking Agent actually calls the price search function.
-	Booking Agent: responsible for searching real-time flight and hotel prices. This is where one of the main limitations lies: we have a limited number of monthly API calls. 
-	Activity Agent: responsible for Japan anime-related events, including pop-up stores or collabo cafés. In the meantime, it only considers events listed at https://collabo-cafe.com/ due to API limitations, but I aim to add other sources to this agent to expand the available event information.

Finally, the research findings or tasks that do not require research will be passed to the Writer Agent or Python program for display.

When receiving user input, a simple Python regex system will first run to check whether the user’s query does not require research (such as modifying plans or asking about previous findings). Inputs that do not require research will be passed directly to the Writer Agent to avoid unnecessary workload for the agent. Other inputs will be passed to the Lead, who will continue the research process above; the Lead also has the right to bypass the Research Agents and go directly to the Writer Agent.
The Research Agents receive data through Text2SQL, external APIs, Google Search, and web scraping, with DuckDB serving as a read-only database. The Writer Agent has no search tools or actual booking tools; it generates structured output to display responses in chat, tables, calendars, and travel options. The responses will be processed by the backend and frontend. <br> <br> 

Travel status, conversation history, and research findings are stored separately: travel status in the browser’s localStorage, and dialogue and research findings in SQLite. For every request, the agent retrieves the most recent travel status (such as booking information and must-follow rules) via dynamic instructions rather than relying solely on previous dialogue. In addition, the system also limits the length of incoming conversation history and reuses previous research findings to reduce token consumption and redundant API calls. Users can remove research results on the frontend, but this does not affect the stored data.

## Evaluation:
There could be two stages for the evaluation: the process evaluation and outcome evaluation. I designed various travel cases to test performance, including searching for single pieces of information, handling complex travel limitations, and handling multi-turn conversations, and defined the tools expected to be called. To systematize the process evaluation, many more tasks and the corresponding tools will need to be designed by humans.<br> <br> 

For the final result, I will check whether all the must-follow rules are followed or broken, whether the nice-to-haves are considered, and whether the agent explains the reason for not satisfying some preferences. In addition, we can compare the SQL search results with the agent’s explanation to verify that the results are correctly delivered. As travel plans are subjective, human scoring to evaluate the practicality, reasonableness, and personalization of recommended plans would also be useful for outcome evaluation. 

## Token Cost:
The system used Regex to identify simple requests, reducing unnecessary agent calls. It also used dynamic instructions to input the information related to the current task. In addition, token consumption is also reduced by limiting conversation history length and reusing research findings. Based on token usage from a single test run, the recorded model cost is approximately $0.014-$0.064, excluding the costs of the Writer and external APIs.

## Metrics:
If I were to scale this up to many users, I would track the token consumption, runtime, API calls, redundant search rate, and the timeout rate. To assess the quality of the results, I will track the violation rate of must-follow constraints, the extent to which user preferences are met, and user feedback on satisfaction with the recommendations. 

## Risks:
My biggest concern is whether the agent can get enough booking information within the API budget. The agent might miss optimal plans simply because it cannot retrieve the necessary information. Excessive and redundant hotel and flight data can also distract the model and increase token costs. I experienced writer timeouts during testing, so I capped the number of searches and trimmed the context to address this issue. Still, if unlimited booking information becomes available in the future, the agent will still receive a large amount of booking information to compare plans.


