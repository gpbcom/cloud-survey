from __future__ import annotations

# Standard Library Imports.
from datetime import date

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field


class PolicyEvent(BaseModel):
    """A dated rule whose effect on the prices is measured.

    Attributes:
        key (str): Its identifier.
        day (date): The day it applies.
        title (str): What it is.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    key: str = Field(min_length=2, max_length=60, pattern=r"^[a-z0-9-]+$", description="Its identifier.")
    day: date = Field(description="The day it applies.")
    title: str = Field(min_length=3, max_length=200, description="What it is.")
