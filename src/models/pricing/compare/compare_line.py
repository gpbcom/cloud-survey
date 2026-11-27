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
from models.pricing.exception import InvalidCompareLineError


class CompareLine(BaseModel):
    """A line of a comparison: the price of a provider (or one of its regions) over time.

    Attributes:
        CHECK (ClassVar[MarketFieldCheck]): The checks of the raw fields.
        key (str): What the line is.
        label (str): Its name in the legend.
        provider (CloudProvider): Its provider.
        region (Optional[str]): Its region (a value per region), `None` for an aggregate of its regions.
        points (List[Tuple[date, float]]): Its values, oldest first: US dollars, or 100 for the reference provider
            in the reference index.
        note (str): Where it comes from and how its regions make it, for its tooltip.
        breakdown (List[Tuple[str, float]]): The cost of each item in the latest value, in US dollars (a workload).
        dashed (bool): Whether it is drawn dashed (an equivalent service, a projected month).
    """

    CHECK: ClassVar[MarketFieldCheck] = MarketFieldCheck()

    model_config = ConfigDict(frozen=True, extra="forbid")

    key: str = Field(description="What the line is.")
    label: str = Field(description="Its name in the legend.")
    provider: CloudProvider = Field(description="Its provider.")
    region: Optional[str] = Field(default=None, description="Its region.")
    points: List[Tuple[date, float]] = Field(default_factory=list, description="Its values, oldest first.")
    note: str = Field(default="", description="Where it comes from.")
    breakdown: List[Tuple[str, float]] = Field(default_factory=list, description="The cost of each item.")
    dashed: bool = Field(default=False, description="Whether it is drawn dashed.")

    @field_validator("key", mode="before")
    def validate_key(cls, value: RawValue) -> RawValue:
        """Validate the raw key: a text of 1 to 900 characters.

        Args:
            value (RawValue): The raw key.

        Returns:
            RawValue: The checked key.

        Raises:
            InvalidCompareLineError: If it is not a text of 1 to 900 characters.
        """
        try:
            return cls.CHECK.text(value, "key", 900)
        except MarketsModelError as e:
            raise InvalidCompareLineError("key", str(value), "a text of 1 to 900 characters") from e

    @field_validator("label", mode="before")
    def validate_label(cls, value: RawValue) -> RawValue:
        """Validate the raw label: a text of 1 to 300 characters.

        Args:
            value (RawValue): The raw label.

        Returns:
            RawValue: The checked label.

        Raises:
            InvalidCompareLineError: If it is not a text of 1 to 300 characters.
        """
        try:
            return cls.CHECK.text(value, "label", 300)
        except MarketsModelError as e:
            raise InvalidCompareLineError("label", str(value), "a text of 1 to 300 characters") from e

    @field_validator("provider", mode="before")
    def validate_provider(cls, value: RawValue) -> RawValue:
        """Validate the raw provider: a cloud provider.

        Args:
            value (RawValue): The raw provider.

        Returns:
            RawValue: The checked provider.

        Raises:
            InvalidCompareLineError: If it is not a cloud provider.
        """
        try:
            return cls.CHECK.choice(value, "provider", [member.value for member in CloudProvider])
        except MarketsModelError as e:
            raise InvalidCompareLineError("provider", str(value), "a cloud provider") from e

    @field_validator("region", mode="before")
    def validate_region(cls, value: RawValue) -> RawValue:
        """Validate the raw region: a text of 1 to 300 characters or nothing.

        Args:
            value (RawValue): The raw region.

        Returns:
            RawValue: The checked region.

        Raises:
            InvalidCompareLineError: If it is not a text of 1 to 300 characters or nothing.
        """
        try:
            return cls.CHECK.text(value, "region", 300, optional=True)
        except MarketsModelError as e:
            raise InvalidCompareLineError("region", str(value), "a text of 1 to 300 characters or nothing") from e

    @field_validator("points", mode="before")
    def validate_points(cls, value: RawValue) -> RawValue:
        """Validate the raw points: a list of dated values.

        Args:
            value (RawValue): The raw points.

        Returns:
            RawValue: The checked points.

        Raises:
            InvalidCompareLineError: If it is not a list of dated values.
        """
        try:
            checked = [] if value is None else cls.CHECK.points(value, "points")
            points: List[JsonValue] = [[day.isoformat(), number] for day, number in checked]
            return points
        except MarketsModelError as e:
            raise InvalidCompareLineError("points", str(value), "a list of dated values") from e

    @field_validator("note", mode="before")
    def validate_note(cls, value: RawValue) -> RawValue:
        """Validate the raw note: a text of at most 600 characters.

        Args:
            value (RawValue): The raw note.

        Returns:
            RawValue: The checked note.

        Raises:
            InvalidCompareLineError: If it is not a text of at most 600 characters.
        """
        try:
            return cls.CHECK.text(value, "note", 600, minimum=0)
        except MarketsModelError as e:
            raise InvalidCompareLineError("note", str(value), "a text of at most 600 characters") from e

    @field_validator("dashed", mode="before")
    def validate_dashed(cls, value: RawValue) -> RawValue:
        """Validate the raw dashed: a flag.

        Args:
            value (RawValue): The raw dashed.

        Returns:
            RawValue: The checked dashed.

        Raises:
            InvalidCompareLineError: If it is not a flag.
        """
        try:
            return cls.CHECK.flag(value, "dashed")
        except MarketsModelError as e:
            raise InvalidCompareLineError("dashed", str(value), "a flag") from e

    @field_validator("breakdown", mode="before")
    def validate_breakdown(cls, value: RawValue) -> RawValue:
        """Validate the raw breakdown: a list of item labels and amounts.

        Args:
            value (RawValue): The raw breakdown.

        Returns:
            RawValue: The checked breakdown.

        Raises:
            InvalidCompareLineError: If it is not a list of labels and numbers.
        """
        if value is None:
            return []
        if not isinstance(value, (list, tuple)) or not all(
            isinstance(pair, (list, tuple))
            and len(pair) == 2
            and isinstance(pair[0], str)
            and isinstance(pair[1], (int, float))
            and not isinstance(pair[1], bool)
            for pair in value
        ):
            raise InvalidCompareLineError("breakdown", str(value), "a list of item labels and amounts")
        pairs: List[JsonValue] = []
        for pair in value:
            if isinstance(pair, (list, tuple)) and isinstance(pair[1], (int, float)):
                pairs.append([str(pair[0]), float(pair[1])])
        return pairs
