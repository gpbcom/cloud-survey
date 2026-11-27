from __future__ import annotations

# Standard Library Imports.
import re
from typing import ClassVar, Pattern

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from models.markets.exception import MarketsModelError
from models.markets.field_check import MarketFieldCheck, RawValue
from models.pricing.enums import WorldArea
from models.pricing.exception import InvalidCountryLocationError


class CountryLocation(BaseModel):
    """Where a country is, the location a company or a region is placed in.

    Attributes:
        CHECK (ClassVar[MarketFieldCheck]): The checks of the raw fields.
        CODE (ClassVar[Pattern[str]]): A country code (ISO 3166-1 alpha-2, lower case).
        code (str): The ISO 3166-1 alpha-2 code, lower case.
        name (str): The country.
        latitude (float): The latitude of its main business centre, in degrees.
        longitude (float): Its longitude, in degrees.
        jurisdiction (str): The legal area its data falls under: `eu` for the European Union member states, else
            its own code.
        area (WorldArea): The area of the world it is grouped in.
    """

    CHECK: ClassVar[MarketFieldCheck] = MarketFieldCheck()
    CODE: ClassVar[Pattern[str]] = re.compile(r"^[a-z]{2}$")

    model_config = ConfigDict(frozen=True, extra="forbid")

    code: str = Field(description="The ISO 3166-1 alpha-2 code.")
    name: str = Field(description="The country.")
    latitude: float = Field(description="The latitude of its main business centre.")
    longitude: float = Field(description="Its longitude.")
    jurisdiction: str = Field(description="The legal area its data falls under.")
    area: WorldArea = Field(description="The area of the world it is grouped in.")

    @field_validator("code", "jurisdiction", mode="before")
    def validate_code(cls, value: RawValue) -> RawValue:
        """Validate a raw country code or jurisdiction: two lower-case letters (upper case accepted).

        Args:
            value (RawValue): The raw code.

        Returns:
            RawValue: The code, lower case.

        Raises:
            InvalidCountryLocationError: If it is not two letters.
        """
        code = value.strip().lower() if isinstance(value, str) else ""
        if not cls.CODE.match(code):
            raise InvalidCountryLocationError("code", str(value), "an ISO 3166-1 alpha-2 code (two letters)")
        return code

    @field_validator("name", mode="before")
    def validate_name(cls, value: RawValue) -> RawValue:
        """Validate the raw country name: a text of 1 to 80 characters.

        Args:
            value (RawValue): The raw name.

        Returns:
            RawValue: The name, trimmed.

        Raises:
            InvalidCountryLocationError: If it is not a text of 1 to 80 characters.
        """
        try:
            return cls.CHECK.text(value, "country name", 80)
        except MarketsModelError as e:
            raise InvalidCountryLocationError("name", str(value), "a text of 1 to 80 characters") from e

    @field_validator("latitude", mode="before")
    def validate_latitude(cls, value: RawValue) -> RawValue:
        """Validate the raw latitude: a number from -90 to 90.

        Args:
            value (RawValue): The raw latitude.

        Returns:
            RawValue: The latitude.

        Raises:
            InvalidCountryLocationError: If it is not a number from -90 to 90.
        """
        try:
            return cls.CHECK.number(value, "latitude", -90, 90)
        except MarketsModelError as e:
            raise InvalidCountryLocationError("latitude", str(value), "a number from -90 to 90") from e

    @field_validator("longitude", mode="before")
    def validate_longitude(cls, value: RawValue) -> RawValue:
        """Validate the raw longitude: a number from -180 to 180.

        Args:
            value (RawValue): The raw longitude.

        Returns:
            RawValue: The longitude.

        Raises:
            InvalidCountryLocationError: If it is not a number from -180 to 180.
        """
        try:
            return cls.CHECK.number(value, "longitude", -180, 180)
        except MarketsModelError as e:
            raise InvalidCountryLocationError("longitude", str(value), "a number from -180 to 180") from e

    @field_validator("area", mode="before")
    def validate_area(cls, value: RawValue) -> RawValue:
        """Validate the raw area: a `WorldArea` value.

        Args:
            value (RawValue): The raw area.

        Returns:
            RawValue: The area.

        Raises:
            InvalidCountryLocationError: If it is not a `WorldArea` value.
        """
        try:
            return cls.CHECK.choice(value, "area", [area.value for area in WorldArea])
        except MarketsModelError as e:
            raise InvalidCountryLocationError("area", str(value), "a world area") from e
