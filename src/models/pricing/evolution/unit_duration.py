from __future__ import annotations

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field


class UnitDuration(BaseModel):
    """The time a price unit stands for, to convert a price into another unit of its family.

    Attributes:
        family (str): The quantity it prices over time, e.g. `gib` for a GiB-hour (empty for a plain time unit).
        hours (float): The hours of one unit, e.g. 730 for a month.

    Notes:
        A price per unit `a` is a price per unit `b` of the same family times `hours(b) / hours(a)`: 7.30 a month
        is 0.01 an hour.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    family: str = Field(default="", max_length=20, description="The quantity it prices over time.")
    hours: float = Field(gt=0, description="The hours of one unit.")
