from __future__ import annotations

# Standard Library Imports.
from datetime import date
from typing import Dict

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.cloud.enums import PriceUnit
from models.pricing.evolution.unit_duration import UnitDuration


class EvolutionConfig(BaseModel):
    """The scope of the price evolution chart (the "Prices" view of the market and price evolution card).

    Attributes:
        default_category (str): The taxonomy category offered first, whose services make a provider's line when no
            service is picked.
        max_products (int): The most services of a provider making its line, and the most services offered in the
            service picker per provider.
        max_lines (int): The most lines drawn at once (the detail of a service shows its most changed prices).
        max_items (int): The most priced items a line follows (a service may have hundreds of thousands of prices: its
            line follows a sample of its items, each through its history).
        items_per_link (int): The most items a line takes per price file or page (a line follows its items from many
            files: the regions of a provider, its price lists).
        sample_per_link (int): The most prices of a service read per price file or page (a service may have millions
            of prices: its median is that of a sample spread over its files).
        timeout_s (int): The longest a price evolution query may run, in seconds.
        since (date): The first month drawn.
        durations (Dict[PriceUnit, UnitDuration]): The time each unit over time stands for: a price is compared in
            another unit of its family (a monthly price in the unit `hour`).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    default_category: str = Field(default="virtual-machines", min_length=1, description="The category offered first.")
    max_products: int = Field(default=400, ge=1, le=5000, description="The most services of a provider.")
    max_lines: int = Field(default=12, ge=1, le=40, description="The most lines drawn at once.")
    max_items: int = Field(default=300, ge=10, le=100000, description="The most items a line follows.")
    items_per_link: int = Field(default=20, ge=1, le=10000, description="The most items taken per price file.")
    sample_per_link: int = Field(default=300, ge=10, le=100000, description="The most prices read per price file.")
    timeout_s: int = Field(default=180, ge=5, le=3600, description="The longest a query may run, in seconds.")
    since: date = Field(default=date(2010, 1, 1), description="The first month drawn.")
    durations: Dict[PriceUnit, UnitDuration] = Field(default_factory=dict, description="The time of the units.")
