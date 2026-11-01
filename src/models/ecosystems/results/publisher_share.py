from __future__ import annotations

# Standard Library Imports.
from typing import Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.cloud.enums import CloudProvider


class PublisherShare(BaseModel):
    """The publishers two marketplaces share, today or at the end of a year.

    Attributes:
        provider (CloudProvider): The marketplace whose publishers are counted (the row).
        rival (CloudProvider): The marketplace they may also list on (the column).
        year (Optional[int]): The year, from the dated listings only, `None` for today from every live listing.
        publishers (int): The row's publishers.
        shared (int): Those also listed on the rival's marketplace.
        share (float): `shared / publishers`, asymmetric: the row's dependence on partners it shares with the rival.
        jaccard (float): The shared publishers over the publishers of either marketplace, symmetric.
    """

    model_config = ConfigDict(frozen=True)

    provider: CloudProvider = Field(description="The marketplace whose publishers are counted.")
    rival: CloudProvider = Field(description="The marketplace they may also list on.")
    year: Optional[int] = Field(default=None, ge=1950, le=2100, description="The year, `None` for today.")
    publishers: int = Field(ge=0, description="The row's publishers.")
    shared: int = Field(ge=0, description="Those also listed on the rival's marketplace.")
    share: float = Field(ge=0, le=1, description="The shared share of the row's publishers.")
    jaccard: float = Field(ge=0, le=1, description="The Jaccard overlap of the two sets of publishers.")
