from __future__ import annotations

# Standard Library Imports.
import re
from typing import ClassVar, List, Optional, Pattern

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationInfo, field_validator

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.drivers.enums import DriverScope, ProviderMetric
from models.drivers.exception import InvalidPeriodError, InvalidTimeFrameError, TargetAmongCriteriaError


class DriverQuery(BaseModel):
    """What a driver analysis explains, with which criteria, over which observations.

    Attributes:
        PERIOD (ClassVar[Pattern[str]]): The format of a quarter.
        target (ProviderMetric): The measure of the rise to explain.
        criteria (List[ProviderMetric]): The candidate drivers.
        scope (DriverScope): One observation per provider (latest quarter), or per provider and quarter.
        lag (int): How many quarters the criteria lead the target (panel only).
        controls (List[ProviderMetric]): The criteria held constant in the partial correlations (e.g. the size).
        providers (List[CloudProvider]): Only these providers, every provider when empty.
        bootstrap (int): The bootstrap resamples of the confidence intervals (0 for none).
        seed (int): The seed of the resampling (the results are reproducible).
        start (Optional[str]): The first quarter of the time frame, written `YYYYQn`, from the first one when `None`.
        end (Optional[str]): The last quarter of the time frame, written `YYYYQn`, up to the latest one when `None`.
        dynamic (bool): Whether the run also computes how each correlation evolves over the time frame.

    Notes:
        In the latest-quarter scope a provider's latest quarter inside the frame is used. In the panel the frame selects
        the quarters of the target: the year-earlier values and the lag may reach before its start, so that the frame
        does not lose a year.
    """

    model_config = ConfigDict(frozen=True)

    PERIOD: ClassVar[Pattern[str]] = re.compile(r"^(19|20)\d{2}Q[1-4]$")

    target: ProviderMetric = Field(description="The measure of the rise to explain.")
    criteria: List[ProviderMetric] = Field(min_length=1, max_length=16, description="The candidate drivers.")
    scope: DriverScope = Field(default=DriverScope.CROSS_SECTION, description="Which observations are used.")
    lag: int = Field(default=0, ge=0, le=8, description="How many quarters the criteria lead the target.")
    controls: List[ProviderMetric] = Field(default_factory=list, max_length=4, description="The controls.")
    providers: List[CloudProvider] = Field(default_factory=list, description="Only these providers.")
    bootstrap: int = Field(default=400, ge=0, le=5000, description="The bootstrap resamples.")
    seed: int = Field(default=7, description="The seed of the resampling.")
    start: Optional[str] = Field(default=None, description="The first quarter of the time frame.")
    end: Optional[str] = Field(default=None, description="The last quarter of the time frame.")
    dynamic: bool = Field(default=False, description="Whether each correlation is also followed over time.")

    @field_validator("controls", "providers", mode="before")
    def validate_list(cls, value: JsonValue) -> JsonValue:
        """Validate a raw list: each value once, in its order.

        Args:
            value (JsonValue): The raw values.

        Returns:
            JsonValue: The values, each once (checked by pydantic afterwards).
        """
        if isinstance(value, list):
            unique: List[JsonValue] = [*dict.fromkeys(str(item) for item in value)]
            return unique
        return value

    @field_validator("criteria", mode="before")
    def validate_criteria(cls, value: JsonValue, info: ValidationInfo) -> JsonValue:
        """Validate the raw criteria: each once, in their order, the target not among them.

        Args:
            value (JsonValue): The raw criteria.
            info (ValidationInfo): The fields validated so far (the target).

        Returns:
            JsonValue: The criteria, each once (checked by pydantic afterwards).

        Raises:
            TargetAmongCriteriaError: If the target is one of the criteria.
        """
        if not isinstance(value, list):
            return value
        unique: List[JsonValue] = [*dict.fromkeys(str(item) for item in value)]
        target = info.data.get("target")
        if target is not None and str(target) in unique:
            raise TargetAmongCriteriaError(str(target))
        return unique

    @field_validator("start", mode="before")
    def validate_start(cls, value: JsonValue) -> JsonValue:
        """Validate the raw first quarter: trimmed, upper-cased, written `YYYYQn`.

        Args:
            value (JsonValue): The raw quarter.

        Returns:
            JsonValue: The quarter, `None` when missing.

        Raises:
            InvalidPeriodError: If it is not a quarter written `YYYYQn`.
        """
        if value is None or not isinstance(value, str):
            return value
        period = value.strip().upper()
        if not cls.PERIOD.match(period):
            raise InvalidPeriodError(value)
        return period

    @field_validator("end", mode="before")
    def validate_end(cls, value: JsonValue, info: ValidationInfo) -> JsonValue:
        """Validate the raw last quarter: written `YYYYQn`, not before the first quarter.

        Args:
            value (JsonValue): The raw quarter.
            info (ValidationInfo): The fields validated so far (the first quarter).

        Returns:
            JsonValue: The quarter, `None` when missing.

        Raises:
            InvalidPeriodError: If it is not a quarter written `YYYYQn`.
            InvalidTimeFrameError: If it comes before the first quarter.
        """
        if value is None or not isinstance(value, str):
            return value
        period = value.strip().upper()
        if not cls.PERIOD.match(period):
            raise InvalidPeriodError(value)
        start = info.data.get("start")
        if isinstance(start, str) and start > period:
            raise InvalidTimeFrameError(start, period)
        return period
