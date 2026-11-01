from __future__ import annotations

# Standard Library Imports.
from typing import Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field


class NicheMarketYear(BaseModel):
    """The overlaps of all the providers compared in a year, summed up.

    Attributes:
        year (int): The year.
        providers (int): The providers compared (enough dated products).
        median (float): The median of the overlaps between them.
        p10 (float): Their 10th percentile.
        p90 (float): Their 90th percentile.
        leaders (Optional[float]): The mean overlap among the configured leaders, `None` with fewer than two.
    """

    model_config = ConfigDict(frozen=True)

    year: int = Field(ge=1950, le=2100, description="The year.")
    providers: int = Field(ge=2, description="The providers compared.")
    median: float = Field(ge=0, description="The median overlap.")
    p10: float = Field(ge=0, description="The 10th percentile.")
    p90: float = Field(ge=0, description="The 90th percentile.")
    leaders: Optional[float] = Field(default=None, ge=0, description="The mean overlap among the leaders.")
