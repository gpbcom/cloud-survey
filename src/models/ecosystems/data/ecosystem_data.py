from __future__ import annotations

# Standard Library Imports.
from typing import List

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.ecosystems.data.marketplace_listing import MarketplaceListing
from models.ecosystems.data.platform_product import PlatformProduct


class EcosystemData(BaseModel):
    """What the ecosystem-cooperation analysis reads from the database.

    Attributes:
        listings (List[MarketplaceListing]): Every marketplace listing with a publisher, live or delisted.
        products (List[PlatformProduct]): The catalogue products of the platforms with a kept category.
    """

    model_config = ConfigDict(frozen=True)

    listings: List[MarketplaceListing] = Field(default_factory=list, description="The marketplace listings.")
    products: List[PlatformProduct] = Field(default_factory=list, description="The platforms' products.")
