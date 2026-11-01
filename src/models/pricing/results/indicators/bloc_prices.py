from __future__ import annotations

# Standard Library Imports.
from typing import Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.cloud.enums import GeoBloc


class BlocPrices(BaseModel):
    """The price indicators of a geopolitical bloc: its providers' products and medians taken together.

    Attributes:
        bloc (GeoBloc): The bloc.
        providers (int): Its providers with a catalogue or a price.
        products (int): Their live catalogue products.
        priced (Optional[float]): The share of them with a public price.
        quote (Optional[float]): The share stated without public price.
        compute (Optional[float]): The median of its providers' compute prices.
        egress (Optional[float]): The median of its providers' egress prices.
    """

    model_config = ConfigDict(frozen=True)

    bloc: GeoBloc = Field(description="The bloc.")
    providers: int = Field(ge=0, description="Its providers.")
    products: int = Field(default=0, ge=0, description="Their live catalogue products.")
    priced: Optional[float] = Field(default=None, ge=0, le=1, description="The share with a public price.")
    quote: Optional[float] = Field(default=None, ge=0, le=1, description="The share without public price.")
    compute: Optional[float] = Field(default=None, ge=0, description="The median compute price.")
    egress: Optional[float] = Field(default=None, ge=0, description="The median egress price.")
