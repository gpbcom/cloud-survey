from __future__ import annotations

# Standard Library Imports.
from datetime import date

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.cloud.enums import CloudProvider


class IndexPoint(BaseModel):
    """The compute price index of a provider in a month: its median vCPU-hour price, 100 at its first month.

    Attributes:
        provider (CloudProvider): The provider.
        month (date): The month end.
        value (float): The index.
        price (float): The median price of a vCPU-hour, in US dollars.
        machines (int): The machine prices behind it.
    """

    model_config = ConfigDict(frozen=True)

    provider: CloudProvider = Field(description="The provider.")
    month: date = Field(description="The month end.")
    value: float = Field(ge=0, description="The index.")
    price: float = Field(ge=0, description="The median price of a vCPU-hour.")
    machines: int = Field(ge=0, description="The machine prices behind it.")
