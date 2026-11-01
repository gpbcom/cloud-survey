from __future__ import annotations

# Standard Library Imports.
from typing import List, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.cloud.enums import CloudProvider


class MarketplaceListing(BaseModel):
    """A software listed on a cloud provider's marketplace, reduced to who publishes it, when and in what categories.

    Attributes:
        provider (CloudProvider): The provider of the marketplace.
        publisher (str): The publisher as the marketplace names it (trimmed).
        year (Optional[int]): The year of the listing date published by the marketplace, `None` when the date was
            only observed by a crawl.
        deleted (Optional[int]): The year the listing left the marketplace, `None` while it is listed.
        categories (List[str]): Its taxonomy categories.
    """

    model_config = ConfigDict(frozen=True)

    provider: CloudProvider = Field(description="The provider of the marketplace.")
    publisher: str = Field(min_length=1, max_length=300, description="The publisher.")
    year: Optional[int] = Field(default=None, ge=1950, le=2100, description="The year of the listing date.")
    deleted: Optional[int] = Field(default=None, ge=1950, le=2100, description="The year it was delisted.")
    categories: List[str] = Field(default_factory=list, description="Its taxonomy categories.")
