from __future__ import annotations

# Standard Library Imports.
from datetime import date
from typing import List, Optional, Tuple

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.cloud.enums import CloudProvider


class PriceEvolutionLine(BaseModel):
    """A line of the price evolution chart: a service, a provider or one priced dimension over time.

    Attributes:
        key (str): What it is, unique in the chart.
        label (str): Its name in the legend.
        provider (CloudProvider): Its provider (its colour).
        product_id (Optional[int]): The service, `None` for a provider line.
        equivalent (bool): Whether it is an equivalent added from the correspondences (drawn dashed).
        points (List[Tuple[date, float]]): Its values, oldest first (month ends, or the steps of a price).
        count (int): The prices behind its latest value (the items priced, for a monthly line).
        note (str): What its hover says beside its value: its sources and how its history is followed.
        archived_until (Optional[date]): The last month priced from an archive, `None` without archived price.
    """

    model_config = ConfigDict(frozen=True)

    key: str = Field(min_length=1, max_length=900, description="What it is.")
    label: str = Field(min_length=1, max_length=300, description="Its name in the legend.")
    provider: CloudProvider = Field(description="Its provider.")
    product_id: Optional[int] = Field(default=None, ge=1, description="The service.")
    equivalent: bool = Field(default=False, description="Whether it is an equivalent added.")
    points: List[Tuple[date, float]] = Field(default_factory=list, description="Its values, oldest first.")
    count: int = Field(default=0, ge=0, description="The prices behind its latest value.")
    note: str = Field(default="", max_length=400, description="Its sources and how its history is followed.")
    archived_until: Optional[date] = Field(default=None, description="The last month priced from an archive.")
