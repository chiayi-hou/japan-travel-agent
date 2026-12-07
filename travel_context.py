"""Explicit, editable travel state sent with each chat turn."""

from typing import Literal
from pydantic import BaseModel, Field


class Priority(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    rank: int = Field(default=3, ge=1, le=30)
    score: int = Field(default=50, ge=0, le=100)


class TravelContext(BaseModel):
    trip_name: str = Field(
        default='My Japan trip',
        max_length=120
    )

    origin: str = Field(default='', max_length=200)
    destination: str = Field(default='', max_length=200)
    travel_window: str = Field(default='', max_length=300)
    travelers: str = Field(default='', max_length=200)

    # Retained for compatibility with older saved trips.
    priority_mode: Literal['rank', 'score'] = 'rank'

    priorities: list[Priority] = Field(
        default_factory=list,
        max_length=30
    )

    must_follow: str = Field(default='', max_length=6000)
    nice_to_have: str = Field(default='', max_length=6000)
    confirmed_bookings: str = Field(default='', max_length=6000)
    existing_plans: str = Field(default='', max_length=6000)

    def prompt_data(self):
        return self.model_dump(
            exclude={'priorities', 'priority_mode'}
        )