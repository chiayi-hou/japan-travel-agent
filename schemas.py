"""Typed contract shared by the Agent and the workspace renderer."""
from typing import Literal
from pydantic import BaseModel, Field

class Source(BaseModel):
    title: str
    url: str

class CalendarDay(BaseModel):
    date: str = Field(description='ISO YYYY-MM-DD, actual date represented')
    label: str = Field(default='',description='Short event or constraint label')
    value: str = Field(default='',description='Observed metric with units; blank if unknown')
    detail: str = ''
    status: Literal['normal','holiday','required','recommended','unknown'] = 'normal'
    weather_code: int | None = Field(default=None, description='WMO code from a real forecast tool result only; filled automatically by the backend, never guess')
    temp_max: float | None = None
    temp_min: float | None = None
    precip_probability: float | None = None

class EventRange(BaseModel):
    title: str
    title_ja: str = ''
    venue: str = ''
    start_date: str = Field(default='', description='Verified venue-specific start date, ISO YYYY-MM-DD, inclusive. Leave blank if not verified; the event is then listed in details only, not on the calendar')
    end_date: str = Field(default='', description='Verified venue-specific end date, ISO YYYY-MM-DD, inclusive. Blank if not verified')
    admission: str = Field(default='', description='Reservation/admission rules and application dates, or not confirmed')
    detail: str = Field(default='', description='Known hours, fees, restrictions, uncertainty; do not invent')
    article_url: str = Field(default='', description='Collabo Cafe article URL for this event, copied from tool results')
    twitter_urls: list[str] = Field(default_factory=list, description='X/Twitter post or account URLs from the article, copied from tool results')
    reservation_url: str = Field(default='', description='Direct reservation/booking URL from the article, if any')
    official_url: str = Field(default='', description='Official event website URL from the article, if any')
    sources: list[Source] = Field(default_factory=list, description='Only additional source links not covered by the URL fields above; usually empty')
    excluded_dates: list[str] = Field(default_factory=list, description='Explicitly documented closed dates in ISO format')

class Plan(BaseModel):
    title: str
    dates: str = ''
    summary: str = ''
    cost: str = ''
    benefits: list[str] = Field(default_factory=list)
    tradeoffs: list[str] = Field(default_factory=list)
    constraints: str = Field(default='', description='Which requirements are satisfied, violated or not yet verified')

class WorkspaceBlock(BaseModel):
    kind: Literal['summary','table','chart','calendar','plans','links']
    section: Literal['live_research','historical'] = Field(default='live_research', description='Where the frontend files this block. historical = past statistics (historical weather, tourism demand, occupancy, guest nights, price indices); live_research = current quotes, forecasts, announced events, transport. Flight and hotel records are shown by the frontend from tool results: do not make blocks for them')
    subsection: Literal['transport','weather','events','other','weather_history','tourism','occupancy','price_index'] = Field(default='other', description='live_research: transport | weather | events | other. historical: weather_history | tourism | occupancy | price_index | other')
    title: str
    description: str = ''
    columns: list[str] = Field(default_factory=list)
    rows: list[list[str]] = Field(default_factory=list)
    chart_labels: list[str] = Field(default_factory=list)
    chart_values: list[float] = Field(default_factory=list)
    chart_unit: str = ''
    calendar_days: list[CalendarDay] = Field(default_factory=list)
    event_ranges: list[EventRange] = Field(default_factory=list)
    calendar_month: str = Field(default='',description='YYYY-MM, first month to display')
    plans: list[Plan] = Field(default_factory=list)
    sources: list[Source] = Field(default_factory=list)
    caveat: str = ''

class CostComponent(BaseModel):
    label: str
    category: Literal['flight','accommodation','airport_transfer','local_transport','other']
    basis: Literal['round_trip','one_way_outbound','one_way_return','per_night','per_person','per_room','stay_total','fixed'] = Field(description='What unit_amount is. A round_trip fare is the whole round trip: never add one-way legs as well')
    unit_amount: float | None = Field(default=None, description='Price exactly as returned by a tool, or null if unknown. Never invent')
    quantity: float = Field(default=1, description='e.g. number of nights for a per_night price; 1 for a fare or stay total')
    currency: str = Field(default='', description='ISO code as returned by the tool, e.g. USD or JPY')
    status: Literal['verified','estimated','unverified','missing'] = Field(default='missing', description='verified: price returned by a search tool; estimated: derived (e.g. nightly price x nights); unverified/missing: not counted')
    source: str = Field(default='', description='Which tool result/source and whether mock or live')
    note: str = ''

class Stay(BaseModel):
    city: str
    hotel: str = ''
    check_in: str = Field(description='ISO date')
    check_out: str = Field(description='ISO date')
    transfer_note: str = Field(default='', description='Hotel transfer / airport access, using the categories in the instructions')

class TravelOption(BaseModel):
    title: str
    departure_date: str = Field(default='', description='ISO date the outbound flight leaves the origin')
    return_date: str = Field(default='', description='ISO date the return flight leaves Japan')
    arrival_date_japan: str = Field(default='', description='ISO local arrival date in Japan from the flight segments; blank if unverified')
    trip_nights: int | None = None
    stays: list[Stay] = Field(default_factory=list)
    geometry: dict = Field(default_factory=dict, description='Filled by the backend; leave empty')
    airport_access: Literal['bus_stops_at_hotel','bus_stops_at_nearby_terminal_or_station','hotel_connected_to_bus_terminal_indoors','needs_additional_transport','not_researched'] = 'not_researched'
    airport_access_detail: str = Field(default='', description='Airport, direction and date the bus serves, or that future schedules are unavailable')
    costs: list[CostComponent] = Field(default_factory=list)
    missing_components: list[str] = Field(default_factory=list, description='Cost parts not researched or not available')
    must_follow: str = Field(default='', description='Each Must Follow item: satisfied, violated or not verified')
    tradeoffs: list[str] = Field(
    default_factory=list,
    description=(
        "Trade-offs based on the user's Must Follow "
        "requirements and Nice to Have preferences, "
        "including explicit conditional preferences. "
        "Do not invent numeric utilities or unsupported "
        "price comparisons."
    )
)
    cost_summary: dict = Field(default_factory=dict, description='Filled by the backend; leave empty')

class ContextChange(BaseModel):
    field: Literal['trip_name','origin','destination','travel_window','travelers','must_follow','nice_to_have','confirmed_bookings','existing_plans']
    value: str = Field(description='Complete replacement value, preserving unchanged items')

class CalendarChange(BaseModel):
    action: Literal['add','remove', 'update_dates']
    ids: list[str] = Field(default_factory=list, description="remove: ids copied from the 'Current calendar' list (use id 'weather' to clear weather forecasts)")
    title: str = Field(default='', description='add: event title')
    title_ja: str = ''
    venue: str = ''
    start_date: str = Field(default='', description='add: ISO YYYY-MM-DD, inclusive')
    end_date: str = Field(default='', description='add: ISO YYYY-MM-DD inclusive; blank for a single day')
    detail: str = ''

class TravelOutput(BaseModel):
    reply: str = Field(description='Natural-language answer for the chat')
    workspace_action: Literal['keep','replace'] = 'keep'
    blocks: list[WorkspaceBlock] = Field(default_factory=list)
    context_changes: list[ContextChange] = Field(default_factory=list)
    options: list[TravelOption] = Field(default_factory=list, description='Travel option comparison cards with cost components; totals are computed by the backend')
    calendar_changes: list[CalendarChange] = Field(default_factory=list, description='Only when the user explicitly asks to add an event to the calendar or to delete calendar items; the calendar otherwise accumulates')
