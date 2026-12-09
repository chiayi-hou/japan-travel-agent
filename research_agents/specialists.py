"""Research roles are separate from reusable data-source tools."""
from copy import copy
from agents import Agent, ModelSettings
from agents.extensions.models.litellm_model import LitellmModel
from instructions import specialist_instructions, task_profile
from runtime.research_scope import sql_only_task
from tools.text2sql import read_mappings, get_enum_values, run_sql, compare_monthly_accommodation
from tools.weather import get_location_coordinates, analyze_historical_weather, get_weather_forecast
from tools.hotels import search_japan_hotels
from tools.flights import search_flight_calendar, search_flights
from tools.web_search import search_web
from tools.collabo_cafe import search_collabo_cafe
import os


def shared_tool(tool):
    # Retain the original SDK schema, guardrails and invoker. Only add per-run
    # coordination around the invocation; never call a raw unguarded SQL function.
    wrapped = copy(tool)
    original = wrapped.on_invoke_tool
    async def invoke(ctx, raw):
        return await ctx.context.invoke(tool.name, original, ctx, raw)
    wrapped.on_invoke_tool = invoke
    return wrapped

SQL = [shared_tool(t) for t in (read_mappings,get_enum_values,run_sql,compare_monthly_accommodation)]
GEO = shared_tool(get_location_coordinates)
WEB = shared_tool(search_web)
TOOLS = {
    'booking': [GEO] + [shared_tool(t) for t in (search_japan_hotels,search_flight_calendar,search_flights)],
    'conditions': SQL + [GEO, WEB] + [shared_tool(t) for t in (analyze_historical_weather,get_weather_forecast)],
    # No Google Search for Activity: Collabo Cafe is its only discovery source.
    'activity': [t for t in SQL if t.name != 'compare_monthly_accommodation'] + [GEO, shared_tool(search_collabo_cafe)],
}
SETTINGS = ModelSettings(extra_args={'vertex_location':'global','timeout':90,'num_retries':0})

def model(role):
    default = 'vertex_ai/gemini-3.5-flash' if role=='lead' else 'vertex_ai/gemini-3.5-flash-lite'
    return LitellmModel(model=os.getenv('TRAVEL_LEAD_MODEL' if role=='lead' else 'TRAVEL_RESEARCH_MODEL',default),api_key='unused')

FLIGHT_TOOLS = ('search_flight_calendar', 'search_flights')
STATS_TOOLS = ('read_mappings', 'get_enum_values', 'run_sql', 'compare_monthly_accommodation')

def tools_for(role, task=''):
    """Tools matching what the assigned task needs. A flights task cannot call hotel tools, a hotel task cannot call
    flight tools, and Booking has only live booking and location tools; Conditions owns SQL and transport."""
    tools = TOOLS[role]
    if role == 'conditions' and sql_only_task(task):
        return SQL
    if role != 'booking' or not task:
        return tools
    prof = task_profile(role, task)
    drop = set()
    if not prof['flights']: drop.update(FLIGHT_TOOLS)
    if not prof['hotels']: drop.add('search_japan_hotels')
    if not prof['web']: drop.add('search_web')
    if not prof['stats']: drop.update(STATS_TOOLS)
    if not prof['hotels']: drop.add('get_location_coordinates')
    return [t for t in tools if t.name not in drop]

def researcher(role, task_id, task=''):
    tools = tools_for(role, task)
    assert role != 'activity' or all(t.name != 'search_web' for t in tools)
    return Agent(name=f'{role.title()} Agent · {task_id}',
                 instructions=specialist_instructions(role, task), model=model(role),
                 model_settings=SETTINGS, tools=tools)
