from __future__ import annotations

# Standard Library Imports.
from datetime import date
from typing import ClassVar, List, Tuple

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.markets.exception import MarketsModelError
from models.markets.field_check import MarketFieldCheck, RawValue
from models.pricing.exception import InvalidItemPriceSeriesError


class ItemPriceSeries(BaseModel):
    """The cheapest price of an item of a usage profile at a provider (and region), month by month.

    Attributes:
        CHECK (ClassVar[MarketFieldCheck]): The checks of the raw fields.
        label (str): The item.
        provider (CloudProvider): The provider.
        region (str): The region (`global` for a price of every region), empty for the cheapest of the regions read.
        points (List[Tuple[date, float]]): The price of each month end, in US dollars per unit of the item, oldest
            first.
    """

    CHECK: ClassVar[MarketFieldCheck] = MarketFieldCheck()

    model_config = ConfigDict(frozen=True, extra="forbid")

    label: str = Field(description="The item.")
    provider: CloudProvider = Field(description="The provider.")
    region: str = Field(default="", description="The region.")
    points: List[Tuple[date, float]] = Field(default_factory=list, description="The price of each month end.")

    @field_validator("label", mode="before")
    def validate_label(cls, value: RawValue) -> RawValue:
        """Validate the raw label: a text of 1 to 120 characters.

        Args:
            value (RawValue): The raw label.

        Returns:
            RawValue: The checked label.

        Raises:
            InvalidItemPriceSeriesError: If it is not a text of 1 to 120 characters.
        """
        try:
            return cls.CHECK.text(value, "label", 120)
        except MarketsModelError as e:
            raise InvalidItemPriceSeriesError("label", str(value), "a text of 1 to 120 characters") from e

    @field_validator("provider", mode="before")
    def validate_provider(cls, value: RawValue) -> RawValue:
        """Validate the raw provider: a cloud provider.

        Args:
            value (RawValue): The raw provider.

        Returns:
            RawValue: The checked provider.

        Raises:
            InvalidItemPriceSeriesError: If it is not a cloud provider.
        """
        try:
            return cls.CHECK.choice(value, "provider", [member.value for member in CloudProvider])
        except MarketsModelError as e:
            raise InvalidItemPriceSeriesError("provider", str(value), "a cloud provider") from e

    @field_validator("region", mode="before")
    def validate_region(cls, value: RawValue) -> RawValue:
        """Validate the raw region: a text of at most 300 characters.

        Args:
            value (RawValue): The raw region.

        Returns:
            RawValue: The checked region.

        Raises:
            InvalidItemPriceSeriesError: If it is not a text of at most 300 characters.
        """
        try:
            return cls.CHECK.text(value, "region", 300, minimum=0)
        except MarketsModelError as e:
            raise InvalidItemPriceSeriesError("region", str(value), "a text of at most 300 characters") from e

    @field_validator("points", mode="before")
    def validate_points(cls, value: RawValue) -> RawValue:
        """Validate the raw points: a list of dated values.

        Args:
            value (RawValue): The raw points.

        Returns:
            RawValue: The checked points.

        Raises:
            InvalidItemPriceSeriesError: If it is not a list of dated values.
        """
        try:
            checked = [] if value is None else cls.CHECK.points(value, "points")
            points: List[JsonValue] = [[day.isoformat(), number] for day, number in checked]
            return points
        except MarketsModelError as e:
            raise InvalidItemPriceSeriesError("points", str(value), "a list of dated values") from e
