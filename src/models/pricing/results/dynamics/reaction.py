from __future__ import annotations

# Standard Library Imports.
from typing import Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.cloud.enums import CloudProvider


class Reaction(BaseModel):
    """Whether the compute price changes of one provider lead another's.

    Attributes:
        first (CloudProvider): The first provider.
        second (CloudProvider): The second provider.
        months (int): The months both indexes cover.
        lag (Optional[int]): The lag of the strongest correlation, in months (positive: the second follows).
        rho (Optional[float]): Its Spearman correlation of the monthly log changes.
        q_value (Optional[float]): Its q-value over the lags tested.
        first_leads (Optional[float]): The Granger p-value of "the first leads the second".
        second_leads (Optional[float]): The Granger p-value of "the second leads the first".
    """

    model_config = ConfigDict(frozen=True)

    first: CloudProvider = Field(description="The first provider.")
    second: CloudProvider = Field(description="The second provider.")
    months: int = Field(ge=0, description="The months both indexes cover.")
    lag: Optional[int] = Field(default=None, description="The lag of the strongest correlation.")
    rho: Optional[float] = Field(default=None, ge=-1, le=1, description="Its Spearman correlation.")
    q_value: Optional[float] = Field(default=None, ge=0, le=1, description="Its q-value.")
    first_leads: Optional[float] = Field(default=None, ge=0, le=1, description="The p-value of the first leading.")
    second_leads: Optional[float] = Field(default=None, ge=0, le=1, description="The p-value of the second leading.")
