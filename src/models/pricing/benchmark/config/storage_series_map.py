from __future__ import annotations

# Standard Library Imports.
import re
from typing import List

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

# First Party Imports.
from models.cloud.enums import CloudProvider, PriceUnit
from models.pricing.exception import InvalidPricingValueError


class StorageSeriesMap(BaseModel):
    """A storage price series of datahub and the stored prices of the same item (`storage_series`).

    Attributes:
        key (str): The series in the datahub file, `<provider>/<service>`.
        title (str): Its name in the report.
        provider (CloudProvider): The provider of the stored prices.
        services (List[str]): Their services (the live, archived list and archived page ones).
        regions (List[str]): Their regions.
        units (List[PriceUnit]): Their units, each read as per gigabyte and month.
        pattern (str): A pattern of their labels (usage type, description, product, meter, row and column texts).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    key: str = Field(min_length=3, max_length=100, description="The series in the datahub file.")
    title: str = Field(min_length=1, max_length=200, description="Its name in the report.")
    provider: CloudProvider = Field(description="The provider of the stored prices.")
    services: List[str] = Field(min_length=1, description="Their services.")
    regions: List[str] = Field(min_length=1, description="Their regions.")
    units: List[PriceUnit] = Field(min_length=1, description="Their units.")
    pattern: str = Field(min_length=1, max_length=500, description="A pattern of their labels.")

    @field_validator("key", mode="before")
    def validate_key(cls, value: JsonValue) -> JsonValue:
        """Validate the raw series key: `<provider>/<service>` in lower case.

        Args:
            value (JsonValue): The raw key.

        Returns:
            JsonValue: The checked key.

        Raises:
            InvalidPricingValueError: If it is not two lower-case names joined by a slash.
        """
        if not isinstance(value, str) or not re.fullmatch(r"[a-z0-9-]+/[a-z0-9-]+", value):
            raise InvalidPricingValueError("storage series", repr(value), "<provider>/<service> in lower case")
        return value

    @field_validator("services", "regions", mode="before")
    def validate_names(cls, value: JsonValue) -> JsonValue:
        """Validate the raw services or regions: names of 1 to 300 characters.

        Args:
            value (JsonValue): The raw names.

        Returns:
            JsonValue: The checked names.

        Raises:
            InvalidPricingValueError: If it is not a list, or a name is empty or longer than 300 characters.
        """
        if not isinstance(value, list):
            raise InvalidPricingValueError("series services or regions", repr(value), "a list of names")
        for name in value:
            if not isinstance(name, str) or not 0 < len(name.strip()) <= 300:
                raise InvalidPricingValueError("series service or region", repr(name), "a name of 1 to 300 characters")
        return value

    @field_validator("pattern", mode="before")
    def validate_pattern(cls, value: JsonValue) -> JsonValue:
        """Validate the raw label pattern: a regular expression.

        Args:
            value (JsonValue): The raw pattern.

        Returns:
            JsonValue: The checked pattern.

        Raises:
            InvalidPricingValueError: If it is not a valid regular expression.
        """
        if not isinstance(value, str):
            raise InvalidPricingValueError("series pattern", repr(value), "a regular expression")
        try:
            re.compile(value)
        except re.error as e:
            raise InvalidPricingValueError("series pattern", value, f"a regular expression ({e})") from e
        return value
