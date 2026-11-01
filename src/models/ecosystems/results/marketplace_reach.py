from __future__ import annotations

# Standard Library Imports.
from typing import Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.cloud.enums import CloudProvider


class MarketplaceReach(BaseModel):
    """A marketplace today: its publishers, how much of it is dated, and how many of its publishers list elsewhere.

    Attributes:
        provider (CloudProvider): The provider of the marketplace.
        listings (int): Its live listings with a publisher.
        dated (int): Those with a listing date published by the marketplace.
        first_year (Optional[int]): The year of its earliest dated listing, `None` when none is dated.
        publishers (int): Its distinct publishers (names compared without case, punctuation and legal suffixes).
        multihomed (int): Those also listed on at least one other marketplace.
        on_leaders (int): Those also listed on at least one leader's marketplace other than this one.
    """

    model_config = ConfigDict(frozen=True)

    provider: CloudProvider = Field(description="The provider of the marketplace.")
    listings: int = Field(ge=0, description="Its live listings with a publisher.")
    dated: int = Field(ge=0, description="Those with a published listing date.")
    first_year: Optional[int] = Field(default=None, ge=1950, le=2100, description="Its earliest dated listing.")
    publishers: int = Field(ge=0, description="Its distinct publishers.")
    multihomed: int = Field(ge=0, description="Those also listed on another marketplace.")
    on_leaders: int = Field(ge=0, description="Those also listed on a leader's marketplace.")
