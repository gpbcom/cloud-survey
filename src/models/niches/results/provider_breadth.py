from __future__ import annotations

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.cloud.enums import CloudProvider


class ProviderBreadth(BaseModel):
    """The niche of a provider in a year: how many domains its catalogue is spread over.

    Attributes:
        provider (CloudProvider): The provider.
        year (int): The year (the catalogue launched up to its end).
        products (int): The dated products offered that year.
        occupied (int): The domains with at least one of them.
        breadth (float): The Levins breadth, 1 / Σ p², from 1 (one domain) to the number of domains.
        standardized (float): The breadth on a 0-1 scale, (B - 1) / (n - 1).
    """

    model_config = ConfigDict(frozen=True)

    provider: CloudProvider = Field(description="The provider.")
    year: int = Field(ge=1950, le=2100, description="The year.")
    products: int = Field(ge=0, description="The dated products offered that year.")
    occupied: int = Field(ge=0, description="The domains occupied.")
    breadth: float = Field(ge=0, description="The Levins breadth.")
    standardized: float = Field(ge=0, le=1, description="The breadth on a 0-1 scale.")
