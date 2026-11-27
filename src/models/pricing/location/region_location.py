from __future__ import annotations

# Standard Library Imports.
import re
from typing import ClassVar, Optional, Pattern

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from models.markets.exception import MarketsModelError
from models.markets.field_check import MarketFieldCheck, RawValue
from models.pricing.exception import InvalidRegionLocationError


class RegionLocation(BaseModel):
    """Where a provider's region is, and how many availability zones it has.

    Attributes:
        CHECK (ClassVar[MarketFieldCheck]): The checks of the raw fields.
        COUNTRY (ClassVar[Pattern[str]]): A country code (ISO 3166-1 alpha-2, lower case).
        code (str): The region, as the prices name it.
        country (str): The ISO 3166-1 alpha-2 code of its country, lower case.
        city (str): Its city or metropolitan area.
        latitude (float): Its latitude, in degrees.
        longitude (float): Its longitude, in degrees.
        zones (int): Its availability zones (1 for a region without zones).
        launched (Optional[int]): The year it opened, `None` when unknown (then always open).
    """

    CHECK: ClassVar[MarketFieldCheck] = MarketFieldCheck()
    COUNTRY: ClassVar[Pattern[str]] = re.compile(r"^[a-z]{2}$")

    model_config = ConfigDict(frozen=True, extra="forbid")

    code: str = Field(description="The region, as the prices name it.")
    country: str = Field(description="The ISO code of its country.")
    city: str = Field(description="Its city.")
    latitude: float = Field(description="Its latitude.")
    longitude: float = Field(description="Its longitude.")
    zones: int = Field(default=1, description="Its availability zones.")
    launched: Optional[int] = Field(default=None, description="The year it opened.")

    @field_validator("code", mode="before")
    def validate_code(cls, value: RawValue) -> RawValue:
        """Validate the raw region code: a text of 1 to 80 characters (YAML may read `3az` as a text only).

        Args:
            value (RawValue): The raw region code.

        Returns:
            RawValue: The code, trimmed.

        Raises:
            InvalidRegionLocationError: If it is not a text of 1 to 80 characters.
        """
        try:
            return cls.CHECK.text(str(value) if isinstance(value, int) else value, "region code", 80)
        except MarketsModelError as e:
            raise InvalidRegionLocationError("code", str(value), "a text of 1 to 80 characters") from e

    @field_validator("country", mode="before")
    def validate_country(cls, value: RawValue) -> RawValue:
        """Validate the raw country: two lower-case letters (upper case accepted).

        Args:
            value (RawValue): The raw country.

        Returns:
            RawValue: The country, lower case.

        Raises:
            InvalidRegionLocationError: If it is not two letters.
        """
        country = value.strip().lower() if isinstance(value, str) else ""
        if not cls.COUNTRY.match(country):
            raise InvalidRegionLocationError("country", str(value), "an ISO 3166-1 alpha-2 code (two letters)")
        return country

    @field_validator("city", mode="before")
    def validate_city(cls, value: RawValue) -> RawValue:
        """Validate the raw city: a text of 1 to 80 characters.

        Args:
            value (RawValue): The raw city.

        Returns:
            RawValue: The city, trimmed.

        Raises:
            InvalidRegionLocationError: If it is not a text of 1 to 80 characters.
        """
        try:
            return cls.CHECK.text(value, "city", 80)
        except MarketsModelError as e:
            raise InvalidRegionLocationError("city", str(value), "a text of 1 to 80 characters") from e

    @field_validator("latitude", mode="before")
    def validate_latitude(cls, value: RawValue) -> RawValue:
        """Validate the raw latitude: a number from -90 to 90.

        Args:
            value (RawValue): The raw latitude.

        Returns:
            RawValue: The latitude.

        Raises:
            InvalidRegionLocationError: If it is not a number from -90 to 90.
        """
        try:
            return cls.CHECK.number(value, "latitude", -90, 90)
        except MarketsModelError as e:
            raise InvalidRegionLocationError("latitude", str(value), "a number from -90 to 90") from e

    @field_validator("longitude", mode="before")
    def validate_longitude(cls, value: RawValue) -> RawValue:
        """Validate the raw longitude: a number from -180 to 180.

        Args:
            value (RawValue): The raw longitude.

        Returns:
            RawValue: The longitude.

        Raises:
            InvalidRegionLocationError: If it is not a number from -180 to 180.
        """
        try:
            return cls.CHECK.number(value, "longitude", -180, 180)
        except MarketsModelError as e:
            raise InvalidRegionLocationError("longitude", str(value), "a number from -180 to 180") from e

    @field_validator("zones", mode="before")
    def validate_zones(cls, value: RawValue) -> RawValue:
        """Validate the raw availability zones: a whole number from 1 to 12.

        Args:
            value (RawValue): The raw zone count.

        Returns:
            RawValue: The zone count.

        Raises:
            InvalidRegionLocationError: If it is not a whole number from 1 to 12.
        """
        try:
            return cls.CHECK.number(value, "zones", 1, 12, integer=True)
        except MarketsModelError as e:
            raise InvalidRegionLocationError("zones", str(value), "a whole number from 1 to 12") from e

    @field_validator("launched", mode="before")
    def validate_launched(cls, value: RawValue) -> RawValue:
        """Validate the raw opening year: a whole number from 2000 to 2100, or nothing.

        Args:
            value (RawValue): The raw year.

        Returns:
            RawValue: The year, `None` when unknown.

        Raises:
            InvalidRegionLocationError: If it is not a year from 2000 to 2100.
        """
        try:
            return cls.CHECK.number(value, "launched", 2000, 2100, optional=True, integer=True)
        except MarketsModelError as e:
            raise InvalidRegionLocationError("launched", str(value), "a year from 2000 to 2100") from e
