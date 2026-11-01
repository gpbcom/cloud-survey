from __future__ import annotations

# Standard Library Imports.
from datetime import date
from typing import Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.cloud.enums import CloudProvider


class ChangeMonth(BaseModel):
    """The price changes of a provider in a month.

    Attributes:
        provider (CloudProvider): The provider.
        month (date): The first day of the month.
        increases (int): The prices raised.
        decreases (int): The prices lowered.
        median (Optional[float]): The median relative change of the changed prices.
        reset (bool): Whether a key reset falls in the month (its changes are then not price changes).
    """

    model_config = ConfigDict(frozen=True)

    provider: CloudProvider = Field(description="The provider.")
    month: date = Field(description="The first day of the month.")
    increases: int = Field(ge=0, description="The prices raised.")
    decreases: int = Field(ge=0, description="The prices lowered.")
    median: Optional[float] = Field(default=None, description="The median relative change.")
    reset: bool = Field(default=False, description="Whether a key reset falls in the month.")
