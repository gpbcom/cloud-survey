from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar, List, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.markets.exception import MarketsModelError
from models.markets.field_check import MarketFieldCheck, RawValue
from models.pricing.exception import InvalidRegionChoiceError


class RegionChoice(BaseModel):
    """The regions a company would use at a provider, from its location, residency rule and redundancy.

    Attributes:
        CHECK (ClassVar[MarketFieldCheck]): The checks of the raw fields.
        provider (CloudProvider): The provider.
        regions (List[str]): The regions priced, nearest first (two for a multi-region deployment), empty when the
            provider is not eligible.
        label (str): What the choice is, for the legend and the tooltips (`eu-west-3 (Paris, 0 km)`).
        distance_km (Optional[float]): How far the nearest region is from the company, in km, `None` when unknown.
        zones (int): The availability zones of the nearest region.
        opened (Optional[int]): The year the latest region of the choice opened, `None` when unknown.
        overridden (bool): Whether a person picked the regions instead of the location.
        reason (str): Why the provider is not eligible, empty when it is.
    """

    CHECK: ClassVar[MarketFieldCheck] = MarketFieldCheck()

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: CloudProvider = Field(description="The provider.")
    regions: List[str] = Field(default_factory=list, description="The regions priced, nearest first.")
    label: str = Field(default="", description="What the choice is.")
    distance_km: Optional[float] = Field(default=None, description="How far the nearest region is.")
    zones: int = Field(default=1, description="The availability zones of the nearest region.")
    opened: Optional[int] = Field(default=None, description="The year the latest region opened.")
    overridden: bool = Field(default=False, description="Whether a person picked the regions.")
    reason: str = Field(default="", description="Why the provider is not eligible.")

    @field_validator("provider", mode="before")
    def validate_provider(cls, value: RawValue) -> RawValue:
        """Validate the raw provider: a cloud provider.

        Args:
            value (RawValue): The raw provider.

        Returns:
            RawValue: The checked provider.

        Raises:
            InvalidRegionChoiceError: If it is not a cloud provider.
        """
        try:
            return cls.CHECK.choice(value, "provider", [member.value for member in CloudProvider])
        except MarketsModelError as e:
            raise InvalidRegionChoiceError("provider", str(value), "a cloud provider") from e

    @field_validator("regions", mode="before")
    def validate_regions(cls, value: RawValue) -> RawValue:
        """Validate the raw regions: a list of region codes.

        Args:
            value (RawValue): The raw regions.

        Returns:
            RawValue: The checked regions.

        Raises:
            InvalidRegionChoiceError: If it is not a list of region codes.
        """
        try:
            return [] if value is None else cls.CHECK.items(value, "regions", "region codes")
        except MarketsModelError as e:
            raise InvalidRegionChoiceError("regions", str(value), "a list of region codes") from e

    @field_validator("label", mode="before")
    def validate_label(cls, value: RawValue) -> RawValue:
        """Validate the raw label: a text of at most 300 characters.

        Args:
            value (RawValue): The raw label.

        Returns:
            RawValue: The checked label.

        Raises:
            InvalidRegionChoiceError: If it is not a text of at most 300 characters.
        """
        try:
            return cls.CHECK.text(value, "label", 300, minimum=0)
        except MarketsModelError as e:
            raise InvalidRegionChoiceError("label", str(value), "a text of at most 300 characters") from e

    @field_validator("distance_km", mode="before")
    def validate_distance_km(cls, value: RawValue) -> RawValue:
        """Validate the raw distance km: a distance of at least 0 km.

        Args:
            value (RawValue): The raw distance km.

        Returns:
            RawValue: The checked distance km.

        Raises:
            InvalidRegionChoiceError: If it is not a distance of at least 0 km.
        """
        try:
            return cls.CHECK.number(value, "distance_km", 0, optional=True)
        except MarketsModelError as e:
            raise InvalidRegionChoiceError("distance_km", str(value), "a distance of at least 0 km") from e

    @field_validator("zones", mode="before")
    def validate_zones(cls, value: RawValue) -> RawValue:
        """Validate the raw zones: a whole number from 1 to 12.

        Args:
            value (RawValue): The raw zones.

        Returns:
            RawValue: The checked zones.

        Raises:
            InvalidRegionChoiceError: If it is not a whole number from 1 to 12.
        """
        try:
            return cls.CHECK.number(value, "zones", 1, 12, integer=True)
        except MarketsModelError as e:
            raise InvalidRegionChoiceError("zones", str(value), "a whole number from 1 to 12") from e

    @field_validator("opened", mode="before")
    def validate_opened(cls, value: RawValue) -> RawValue:
        """Validate the raw opened: a year from 2000 to 2100.

        Args:
            value (RawValue): The raw opened.

        Returns:
            RawValue: The checked opened.

        Raises:
            InvalidRegionChoiceError: If it is not a year from 2000 to 2100.
        """
        try:
            return cls.CHECK.number(value, "opened", 2000, 2100, integer=True, optional=True)
        except MarketsModelError as e:
            raise InvalidRegionChoiceError("opened", str(value), "a year from 2000 to 2100") from e

    @field_validator("overridden", mode="before")
    def validate_overridden(cls, value: RawValue) -> RawValue:
        """Validate the raw overridden: a flag.

        Args:
            value (RawValue): The raw overridden.

        Returns:
            RawValue: The checked overridden.

        Raises:
            InvalidRegionChoiceError: If it is not a flag.
        """
        try:
            return cls.CHECK.flag(value, "overridden")
        except MarketsModelError as e:
            raise InvalidRegionChoiceError("overridden", str(value), "a flag") from e

    @field_validator("reason", mode="before")
    def validate_reason(cls, value: RawValue) -> RawValue:
        """Validate the raw reason: a text of at most 300 characters.

        Args:
            value (RawValue): The raw reason.

        Returns:
            RawValue: The checked reason.

        Raises:
            InvalidRegionChoiceError: If it is not a text of at most 300 characters.
        """
        try:
            return cls.CHECK.text(value, "reason", 300, minimum=0)
        except MarketsModelError as e:
            raise InvalidRegionChoiceError("reason", str(value), "a text of at most 300 characters") from e

    ############################
    # Publicly Exposed Methods #
    ############################

    def eligible(self) -> bool:
        """Say whether the provider has regions the company may use.

        Returns:
            bool: Whether it has.
        """
        return bool(self.regions)
