from __future__ import annotations

# Standard Library Imports.
from datetime import date
from typing import Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.cloud.enums import CloudProvider


class MonthlyValue(BaseModel):
    """A monthly value of a provider (a compute or an egress price), possibly of one region.

    Attributes:
        provider (CloudProvider): The provider.
        month (date): The month end.
        value (float): The value, in US dollars.
        count (int): The prices behind it (machines, or regions).
        region (Optional[str]): The region, `None` for the provider as a whole.
    """

    model_config = ConfigDict(frozen=True)

    provider: CloudProvider = Field(description="The provider.")
    month: date = Field(description="The month end.")
    value: float = Field(ge=0, description="The value, in US dollars.")
    count: int = Field(default=1, ge=0, description="The prices behind it.")
    region: Optional[str] = Field(default=None, max_length=200, description="The region.")
