from __future__ import annotations

# Standard Library Imports.
from datetime import date
from typing import Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.cloud.enums import CloudProvider


class ProviderPrices(BaseModel):
    """The price indicators of a provider, as of the latest month.

    Attributes:
        provider (CloudProvider): The provider.
        products (int): Its live catalogue products.
        priced (Optional[float]): The share of them with a public price, `None` without catalogue.
        quote (Optional[float]): The share stated without public price.
        compute (Optional[float]): The median on-demand price of a vCPU-hour of a plain virtual machine, in US dollars.
        machines (int): The machine prices behind it.
        egress (Optional[float]): The median first paid tier of internet egress over its regions, in US dollars per GiB.
        regions (int): The regions behind it.
        free_tiers (int): Its live free tiers and trials.
        month (Optional[date]): The month end of the compute and egress prices.
    """

    model_config = ConfigDict(frozen=True)

    provider: CloudProvider = Field(description="The provider.")
    products: int = Field(default=0, ge=0, description="Its live catalogue products.")
    priced: Optional[float] = Field(default=None, ge=0, le=1, description="The share with a public price.")
    quote: Optional[float] = Field(default=None, ge=0, le=1, description="The share without public price.")
    compute: Optional[float] = Field(default=None, ge=0, description="The median price of a vCPU-hour.")
    machines: int = Field(default=0, ge=0, description="The machine prices behind it.")
    egress: Optional[float] = Field(default=None, ge=0, description="The median first tier of egress.")
    regions: int = Field(default=0, ge=0, description="The regions behind it.")
    free_tiers: int = Field(default=0, ge=0, description="Its free tiers and trials.")
    month: Optional[date] = Field(default=None, description="The month end of the prices.")
