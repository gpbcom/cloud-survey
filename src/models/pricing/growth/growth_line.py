from __future__ import annotations

# Standard Library Imports.
from datetime import date
from typing import ClassVar, List, Optional, Tuple

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.markets.exception import MarketsModelError
from models.markets.field_check import MarketFieldCheck, RawValue
from models.pricing.enums import GrowthGap
from models.pricing.exception import InvalidGrowthLineError


class GrowthLine(BaseModel):
    """The cost of a growth scenario at a provider, month by month from the founding.

    Attributes:
        CHECK (ClassVar[MarketFieldCheck]): The checks of the raw fields.
        provider (CloudProvider): The provider.
        regions (str): The regions priced.
        monthly (List[Tuple[date, float]]): The cost of each month the provider is priced, free tiers applied, in US
            dollars.
        cumulative (List[Tuple[date, float]]): The total spent from the founding to each month, in US dollars.
        free_saved (float): What the free tiers and credits saved over the scenario, in US dollars.
        projected_from (Optional[date]): The first month past the stored history, priced at the latest prices,
            `None` when none is.
        gaps (List[Tuple[date, GrowthGap]]): The months without cost, and why (a service not launched yet, a region
            not open...).
    """

    CHECK: ClassVar[MarketFieldCheck] = MarketFieldCheck()

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: CloudProvider = Field(description="The provider.")
    regions: str = Field(default="", description="The regions priced.")
    monthly: List[Tuple[date, float]] = Field(default_factory=list, description="The cost of each month.")
    cumulative: List[Tuple[date, float]] = Field(
        default_factory=list, description="The total spent since the founding."
    )
    free_saved: float = Field(default=0.0, description="What the free tiers and credits saved.")
    projected_from: Optional[date] = Field(default=None, description="The first month priced at the latest prices.")
    gaps: List[Tuple[date, GrowthGap]] = Field(default_factory=list, description="The months without cost, and why.")

    @field_validator("provider", mode="before")
    def validate_provider(cls, value: RawValue) -> RawValue:
        """Validate the raw provider: a cloud provider.

        Args:
            value (RawValue): The raw provider.

        Returns:
            RawValue: The checked provider.

        Raises:
            InvalidGrowthLineError: If it is not a cloud provider.
        """
        try:
            return cls.CHECK.choice(value, "provider", [member.value for member in CloudProvider])
        except MarketsModelError as e:
            raise InvalidGrowthLineError("provider", str(value), "a cloud provider") from e

    @field_validator("regions", mode="before")
    def validate_regions(cls, value: RawValue) -> RawValue:
        """Validate the raw regions: a text of at most 300 characters.

        Args:
            value (RawValue): The raw regions.

        Returns:
            RawValue: The checked regions.

        Raises:
            InvalidGrowthLineError: If it is not a text of at most 300 characters.
        """
        try:
            return cls.CHECK.text(value, "regions", 300, minimum=0)
        except MarketsModelError as e:
            raise InvalidGrowthLineError("regions", str(value), "a text of at most 300 characters") from e

    @field_validator("monthly", mode="before")
    def validate_monthly(cls, value: RawValue) -> RawValue:
        """Validate the raw monthly: a list of dated values.

        Args:
            value (RawValue): The raw monthly.

        Returns:
            RawValue: The checked monthly.

        Raises:
            InvalidGrowthLineError: If it is not a list of dated values.
        """
        try:
            checked = [] if value is None else cls.CHECK.points(value, "monthly")
            points: List[JsonValue] = [[day.isoformat(), number] for day, number in checked]
            return points
        except MarketsModelError as e:
            raise InvalidGrowthLineError("monthly", str(value), "a list of dated values") from e

    @field_validator("cumulative", mode="before")
    def validate_cumulative(cls, value: RawValue) -> RawValue:
        """Validate the raw cumulative: a list of dated values.

        Args:
            value (RawValue): The raw cumulative.

        Returns:
            RawValue: The checked cumulative.

        Raises:
            InvalidGrowthLineError: If it is not a list of dated values.
        """
        try:
            checked = [] if value is None else cls.CHECK.points(value, "cumulative")
            points: List[JsonValue] = [[day.isoformat(), number] for day, number in checked]
            return points
        except MarketsModelError as e:
            raise InvalidGrowthLineError("cumulative", str(value), "a list of dated values") from e

    @field_validator("free_saved", mode="before")
    def validate_free_saved(cls, value: RawValue) -> RawValue:
        """Validate the raw free saved: a number of at least 0.

        Args:
            value (RawValue): The raw free saved.

        Returns:
            RawValue: The checked free saved.

        Raises:
            InvalidGrowthLineError: If it is not a number of at least 0.
        """
        try:
            return cls.CHECK.number(value, "free_saved", 0)
        except MarketsModelError as e:
            raise InvalidGrowthLineError("free_saved", str(value), "a number of at least 0") from e

    @field_validator("projected_from", mode="before")
    def validate_projected_from(cls, value: RawValue) -> RawValue:
        """Validate the raw projected from: a day or nothing.

        Args:
            value (RawValue): The raw projected from.

        Returns:
            RawValue: The checked projected from.

        Raises:
            InvalidGrowthLineError: If it is not a day or nothing.
        """
        try:
            return cls.CHECK.day(value, "projected_from", optional=True)
        except MarketsModelError as e:
            raise InvalidGrowthLineError("projected_from", str(value), "a day or nothing") from e

    @field_validator("gaps", mode="before")
    def validate_gaps(cls, value: RawValue) -> RawValue:
        """Validate the raw gaps: a list of months and reasons.

        Args:
            value (RawValue): The raw gaps.

        Returns:
            RawValue: The checked gaps.

        Raises:
            InvalidGrowthLineError: If it is not a list of months and reasons.
        """
        if value is None:
            return []
        if not isinstance(value, (list, tuple)):
            raise InvalidGrowthLineError("gaps", str(value), "a list of months and reasons")
        known = [gap.value for gap in GrowthGap]
        gaps: List[JsonValue] = []
        for item in value:
            if not isinstance(item, (list, tuple)) or len(item) != 2 or str(item[1]) not in known:
                raise InvalidGrowthLineError("gaps", str(item), "a month and a reason per gap")
            gaps.append([item[0], str(item[1])])
        return gaps
