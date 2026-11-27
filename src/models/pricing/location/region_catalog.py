from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar, Dict, List, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator, model_validator

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.markets.exception import MarketsModelError
from models.markets.field_check import MarketFieldCheck, RawValue
from models.pricing.exception import InvalidRegionCatalogError
from models.pricing.location.country_location import CountryLocation
from models.pricing.location.provider_regions import ProviderRegions
from models.pricing.location.region_guess import RegionGuess


class RegionCatalog(BaseModel):
    """Where the countries and the providers' regions are (`conf/prices/regions.yaml`).

    Attributes:
        CHECK (ClassVar[MarketFieldCheck]): The checks of the raw fields.
        KEYS (ClassVar[Dict[str, str]]): The key naming each item of a list field (each key once).
        countries (List[CountryLocation]): The countries a company or a region is placed in.
        providers (List[ProviderRegions]): The regions of each provider curated.
        guesses (List[RegionGuess]): Where the regions not curated are, from the names their codes carry.
    """

    CHECK: ClassVar[MarketFieldCheck] = MarketFieldCheck()
    KEYS: ClassVar[Dict[str, str]] = {"countries": "code", "providers": "provider", "guesses": "pattern"}

    model_config = ConfigDict(frozen=True, extra="forbid")

    countries: List[CountryLocation] = Field(default_factory=list, description="The countries.")
    providers: List[ProviderRegions] = Field(default_factory=list, description="The regions of each provider.")
    guesses: List[RegionGuess] = Field(default_factory=list, description="Where the regions not curated are.")

    @field_validator("countries", "providers", "guesses", mode="before")
    def validate_entries(cls, value: RawValue, info: ValidationInfo) -> RawValue:
        """Validate a raw list of the catalogue: a list, each country, provider or pattern once.

        Args:
            value (RawValue): The raw list.
            info (ValidationInfo): The field validated.

        Returns:
            RawValue: The items (validated by their model afterwards).

        Raises:
            InvalidRegionCatalogError: If it is not a list, or names an entry twice.
        """
        field = str(info.field_name)
        if value is None:
            return []
        try:
            items = cls.CHECK.items(value, field, "mappings")
        except MarketsModelError as e:
            raise InvalidRegionCatalogError(field, str(value), "a list") from e
        keys = [str(item.get(cls.KEYS[field])) for item in items if isinstance(item, dict)]
        twice = sorted({key for key in keys if keys.count(key) > 1})
        if twice:
            raise InvalidRegionCatalogError(field, ", ".join(twice), f"each {cls.KEYS[field]} once")
        return items

    @model_validator(mode="after")
    def validate_countries(self) -> RegionCatalog:
        """Validate that every region and guess is placed in a listed country.

        Returns:
            RegionCatalog: The catalogue.

        Raises:
            InvalidRegionCatalogError: If a region or a guess names a country not listed.
        """
        listed = {country.code for country in self.countries}
        placed = [
            (f"{regions.provider.value} {region.code}", region.country)
            for regions in self.providers
            for region in regions.regions
        ]
        placed += [(guess.pattern, guess.country) for guess in self.guesses]
        unknown = sorted(f"{what} ({country})" for what, country in placed if country not in listed)
        if unknown:
            raise InvalidRegionCatalogError("countries", ", ".join(unknown), "a listed country for every region")
        return self

    ############################
    # Publicly Exposed Methods #
    ############################

    def country(self, code: str) -> Optional[CountryLocation]:
        """Get a country.

        Args:
            code (str): Its ISO code (its case ignored).

        Returns:
            Optional[CountryLocation]: The country, `None` when it is not listed.
        """
        return next((country for country in self.countries if country.code == code.lower()), None)

    def of(self, provider: CloudProvider) -> Optional[ProviderRegions]:
        """Get the regions of a provider.

        Args:
            provider (CloudProvider): The provider.

        Returns:
            Optional[ProviderRegions]: Its regions, `None` when it is not curated.
        """
        return next((regions for regions in self.providers if regions.provider == provider), None)
