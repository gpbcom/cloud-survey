from __future__ import annotations

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.cloud.enums import CloudProvider


class Backtest(BaseModel):
    """The one-month forecasts of a provider's compute index, made month by month, against the naive benchmark.

    Attributes:
        provider (CloudProvider): The provider.
        forecasts (int): The months forecast (each from the months before only).
        naive (float): The mean absolute error of the naive forecast (next month as this month), in log points.
        drift (float): The same for the drift forecast (this month plus the mean past change).
        ratio (float): The drift error over the naive error: below 1 the drift beats the benchmark.
    """

    model_config = ConfigDict(frozen=True)

    provider: CloudProvider = Field(description="The provider.")
    forecasts: int = Field(ge=1, description="The months forecast.")
    naive: float = Field(ge=0, description="The naive error.")
    drift: float = Field(ge=0, description="The drift error.")
    ratio: float = Field(ge=0, description="The drift error over the naive error.")
