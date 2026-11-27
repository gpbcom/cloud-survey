from __future__ import annotations

# Standard Library Imports.
import re
from typing import ClassVar, Pattern

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from models.markets.exception import MarketsModelError
from models.markets.field_check import MarketFieldCheck, RawValue
from models.pricing.exception import InvalidRegionGuessError


class RegionGuess(BaseModel):
    """Where a region not curated is, from a city or country name its code carries (`Frankfurt-2`).

    Attributes:
        CHECK (ClassVar[MarketFieldCheck]): The checks of the raw fields.
        COUNTRY (ClassVar[Pattern[str]]): A country code (ISO 3166-1 alpha-2, lower case).
        pattern (str): The regular expression matched in the code, without case.
        country (str): The ISO code of the country, lower case.
        city (str): The city.
        latitude (float): Its latitude, in degrees.
        longitude (float): Its longitude, in degrees.
    """

    CHECK: ClassVar[MarketFieldCheck] = MarketFieldCheck()
    COUNTRY: ClassVar[Pattern[str]] = re.compile(r"^[a-z]{2}$")

    model_config = ConfigDict(frozen=True, extra="forbid")

    pattern: str = Field(description="The regular expression matched in the code.")
    country: str = Field(description="The ISO code of the country.")
    city: str = Field(description="The city.")
    latitude: float = Field(description="Its latitude.")
    longitude: float = Field(description="Its longitude.")

    @field_validator("pattern", mode="before")
    def validate_pattern(cls, value: RawValue) -> RawValue:
        """Validate the raw pattern: a regular expression of 1 to 200 characters.

        Args:
            value (RawValue): The raw pattern.

        Returns:
            RawValue: The pattern.

        Raises:
            InvalidRegionGuessError: If it is not a valid regular expression of 1 to 200 characters.
        """
        try:
            pattern = cls.CHECK.text(value, "pattern", 200, collapse=False)
            re.compile(pattern or "")
        except (MarketsModelError, re.error) as e:
            raise InvalidRegionGuessError("pattern", str(value), "a regular expression of 1 to 200 characters") from e
        return pattern

    @field_validator("country", mode="before")
    def validate_country(cls, value: RawValue) -> RawValue:
        """Validate the raw country: two lower-case letters (upper case accepted).

        Args:
            value (RawValue): The raw country.

        Returns:
            RawValue: The country, lower case.

        Raises:
            InvalidRegionGuessError: If it is not two letters.
        """
        country = value.strip().lower() if isinstance(value, str) else ""
        if not cls.COUNTRY.match(country):
            raise InvalidRegionGuessError("country", str(value), "an ISO 3166-1 alpha-2 code (two letters)")
        return country

    @field_validator("city", mode="before")
    def validate_city(cls, value: RawValue) -> RawValue:
        """Validate the raw city: a text of 1 to 80 characters.

        Args:
            value (RawValue): The raw city.

        Returns:
            RawValue: The city, trimmed.

        Raises:
            InvalidRegionGuessError: If it is not a text of 1 to 80 characters.
        """
        try:
            return cls.CHECK.text(value, "city", 80)
        except MarketsModelError as e:
            raise InvalidRegionGuessError("city", str(value), "a text of 1 to 80 characters") from e

    @field_validator("latitude", mode="before")
    def validate_latitude(cls, value: RawValue) -> RawValue:
        """Validate the raw latitude: a number from -90 to 90.

        Args:
            value (RawValue): The raw latitude.

        Returns:
            RawValue: The latitude.

        Raises:
            InvalidRegionGuessError: If it is not a number from -90 to 90.
        """
        try:
            return cls.CHECK.number(value, "latitude", -90, 90)
        except MarketsModelError as e:
            raise InvalidRegionGuessError("latitude", str(value), "a number from -90 to 90") from e

    @field_validator("longitude", mode="before")
    def validate_longitude(cls, value: RawValue) -> RawValue:
        """Validate the raw longitude: a number from -180 to 180.

        Args:
            value (RawValue): The raw longitude.

        Returns:
            RawValue: The longitude.

        Raises:
            InvalidRegionGuessError: If it is not a number from -180 to 180.
        """
        try:
            return cls.CHECK.number(value, "longitude", -180, 180)
        except MarketsModelError as e:
            raise InvalidRegionGuessError("longitude", str(value), "a number from -180 to 180") from e
