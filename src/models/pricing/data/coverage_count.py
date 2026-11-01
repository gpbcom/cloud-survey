from __future__ import annotations

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.cloud.enums import CloudProvider


class CoverageCount(BaseModel):
    """How a provider's live catalogue products are priced today.

    Attributes:
        provider (CloudProvider): The provider.
        products (int): Its live catalogue products.
        priced (int): Those with a public price (free included).
        stated (int): Those stated without public price (quote, included in another service, not public).
    """

    model_config = ConfigDict(frozen=True)

    provider: CloudProvider = Field(description="The provider.")
    products: int = Field(ge=0, description="Its live catalogue products.")
    priced: int = Field(ge=0, description="Those with a public price.")
    stated: int = Field(ge=0, description="Those stated without public price.")
