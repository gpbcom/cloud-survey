from __future__ import annotations

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.cloud.enums import CloudProvider


class NicheCoverage(BaseModel):
    """How much of a provider's live catalogue is dated, so how far its past niches can be trusted.

    Attributes:
        provider (CloudProvider): The provider.
        products (int): Its live products with a kept domain.
        dated (int): Those with a published launch date.
    """

    model_config = ConfigDict(frozen=True)

    provider: CloudProvider = Field(description="The provider.")
    products: int = Field(ge=0, description="Its live products with a kept domain.")
    dated: int = Field(ge=0, description="Those with a published launch date.")
