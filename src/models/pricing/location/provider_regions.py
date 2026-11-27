from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar, Dict, List

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.markets.exception import MarketsModelError
from models.markets.field_check import MarketFieldCheck, RawValue
from models.pricing.enums import WorldArea
from models.pricing.exception import InvalidProviderRegionsError
from models.pricing.location.region_location import RegionLocation


class ProviderRegions(BaseModel):
    """The regions of a provider, where they are, and what its codes spanning several regions stand for.

    Attributes:
        CHECK (ClassVar[MarketFieldCheck]): The checks of the raw fields.
        provider (CloudProvider): The provider.
        regions (List[RegionLocation]): Its regions, each code once.
        areas (Dict[str, WorldArea]): Its codes priced over an area (`eu`, `nam4`, `Europe`...), by code.
        sites (List[str]): The regions its prices named `global` apply in (a provider pricing every region alike),
            its regions when empty.
    """

    CHECK: ClassVar[MarketFieldCheck] = MarketFieldCheck()

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: CloudProvider = Field(description="The provider.")
    regions: List[RegionLocation] = Field(default_factory=list, description="Its regions.")
    areas: Dict[str, WorldArea] = Field(default_factory=dict, description="Its codes priced over an area.")
    sites: List[str] = Field(default_factory=list, description="The regions its global prices apply in.")

    @field_validator("provider", mode="before")
    def validate_provider(cls, value: RawValue) -> RawValue:
        """Validate the raw provider: a `CloudProvider` value.

        Args:
            value (RawValue): The raw provider.

        Returns:
            RawValue: The provider.

        Raises:
            InvalidProviderRegionsError: If it is not a `CloudProvider` value.
        """
        try:
            return cls.CHECK.choice(value, "provider", [provider.value for provider in CloudProvider])
        except MarketsModelError as e:
            raise InvalidProviderRegionsError("provider", str(value), "a cloud provider") from e

    @field_validator("regions", mode="before")
    def validate_regions(cls, value: RawValue) -> RawValue:
        """Validate the raw regions: a list, each code once.

        Args:
            value (RawValue): The raw regions.

        Returns:
            RawValue: The regions (validated by their model afterwards).

        Raises:
            InvalidProviderRegionsError: If it is not a list, or names a code twice.
        """
        try:
            items = cls.CHECK.items(value, "regions", "regions")
        except MarketsModelError as e:
            raise InvalidProviderRegionsError("regions", str(value), "a list of regions") from e
        codes = [str(item.get("code")) for item in items if isinstance(item, dict)]
        twice = sorted({code for code in codes if codes.count(code) > 1})
        if twice:
            raise InvalidProviderRegionsError("regions", ", ".join(twice), "each region code once")
        return items

    @field_validator("areas", mode="before")
    def validate_areas(cls, value: RawValue) -> RawValue:
        """Validate the raw area codes: a mapping of codes to `WorldArea` values.

        Args:
            value (RawValue): The raw area codes.

        Returns:
            RawValue: The codes, trimmed, and their areas.

        Raises:
            InvalidProviderRegionsError: If it is not a mapping of texts to world areas.
        """
        if value is None:
            return {}
        if not isinstance(value, dict):
            raise InvalidProviderRegionsError("areas", str(value), "a mapping of codes to world areas")
        areas: Dict[str, JsonValue] = {}
        for code, area in value.items():
            if str(area) not in [member.value for member in WorldArea]:
                raise InvalidProviderRegionsError("areas", f"{code}: {area}", "a world area per code")
            areas[str(code).strip()] = area
        return areas

    @field_validator("sites", mode="before")
    def validate_sites(cls, value: RawValue) -> RawValue:
        """Validate the raw sites: a list of region codes.

        Args:
            value (RawValue): The raw sites.

        Returns:
            RawValue: The codes, trimmed.

        Raises:
            InvalidProviderRegionsError: If it is not a list of texts.
        """
        if value is None:
            return []
        try:
            return [cls.CHECK.text(site, "site", 80) for site in cls.CHECK.items(value, "sites", "region codes")]
        except MarketsModelError as e:
            raise InvalidProviderRegionsError("sites", str(value), "a list of region codes") from e
