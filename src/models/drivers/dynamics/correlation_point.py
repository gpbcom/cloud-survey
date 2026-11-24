from __future__ import annotations

# Standard Library Imports.
import re
from typing import ClassVar, Optional, Pattern

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

# First Party Imports.
from models.drivers.exception import InvalidPeriodError


class CorrelationPoint(BaseModel):
    """The correlation of a criterion with the target at one quarter of a time frame.

    Attributes:
        PERIOD (ClassVar[Pattern[str]]): The format of a quarter.
        period (str): The quarter, written `YYYYQn`.
        rho (float): The Spearman correlation, from -1 to 1.
        low (Optional[float]): The lower bound of its 95% bootstrap interval, `None` with too few providers.
        high (Optional[float]): The upper bound of its 95% bootstrap interval, `None` with too few providers.
        q_value (float): Its Benjamini-Hochberg q-value (the criteria tested together at this quarter).
        partial (Optional[float]): The correlation once the controls are held constant, `None` without controls.
        observations (int): The observations of this quarter holding both measures.
    """

    model_config = ConfigDict(frozen=True)

    PERIOD: ClassVar[Pattern[str]] = re.compile(r"^(19|20)\d{2}Q[1-4]$")

    period: str = Field(description="The quarter, written YYYYQn.")
    rho: float = Field(ge=-1, le=1, description="The Spearman correlation.")
    low: Optional[float] = Field(default=None, description="The lower bound of its interval.")
    high: Optional[float] = Field(default=None, description="The upper bound of its interval.")
    q_value: float = Field(ge=0, le=1, description="Its Benjamini-Hochberg q-value.")
    partial: Optional[float] = Field(default=None, description="The correlation with the controls held constant.")
    observations: int = Field(ge=0, description="The observations holding both measures.")

    @field_validator("period", mode="before")
    def validate_period(cls, value: JsonValue) -> JsonValue:
        """Validate the raw quarter: trimmed, upper-cased, written `YYYYQn`.

        Args:
            value (JsonValue): The raw quarter.

        Returns:
            JsonValue: The quarter.

        Raises:
            InvalidPeriodError: If it is not a quarter written `YYYYQn`.
        """
        if not isinstance(value, str):
            return value
        period = value.strip().upper()
        if not cls.PERIOD.match(period):
            raise InvalidPeriodError(value)
        return period
