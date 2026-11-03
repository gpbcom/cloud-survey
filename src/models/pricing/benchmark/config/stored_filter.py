from __future__ import annotations

# Standard Library Imports.
import re
from typing import Dict, List

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

# First Party Imports.
from models.pricing.exception import InvalidPricingValueError


class StoredFilter(BaseModel):
    """Which stored current prices of a provider are its on-demand instance prices (`stored` of the benchmark).

    Attributes:
        os (List[str]): The systems kept, every system when empty.
        attributes (Dict[str, str]): The attribute values a price must have.
        absent (List[str]): The attributes a price must not have (or have as `NA`).
        label_keys (List[str]): The attributes joined into the label of a price.
        exclude (str): A pattern of the labels left out, none when empty.

    Notes:
        The prices left out by `exclude` are counted: Azure prices its spot and low-priority meters as on-demand
        consumption, and the benchmark reports how many such rows are stored as on-demand prices.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    os: List[str] = Field(default_factory=list, description="The systems kept.")
    attributes: Dict[str, str] = Field(default_factory=dict, description="The attribute values required.")
    absent: List[str] = Field(default_factory=list, description="The attributes that must be absent.")
    label_keys: List[str] = Field(default_factory=list, description="The attributes of the label.")
    exclude: str = Field(default="", max_length=300, description="A pattern of the labels left out.")

    @field_validator("os", mode="before")
    def validate_os(cls, value: JsonValue) -> JsonValue:
        """Validate the raw systems kept: names of 1 to 60 characters.

        Args:
            value (JsonValue): The raw systems.

        Returns:
            JsonValue: The checked systems.

        Raises:
            InvalidPricingValueError: If it is not a list, or a name is empty or longer than 60 characters.
        """
        if not isinstance(value, list):
            raise InvalidPricingValueError("systems", repr(value), "a list of system names")
        for name in value:
            if not isinstance(name, str) or not 0 < len(name.strip()) <= 60:
                raise InvalidPricingValueError("system", repr(name), "a system name of 1 to 60 characters")
        return value

    @field_validator("absent", "label_keys", mode="before")
    def validate_keys(cls, value: JsonValue) -> JsonValue:
        """Validate raw attribute names: 1 to 80 characters each.

        Args:
            value (JsonValue): The raw attribute names.

        Returns:
            JsonValue: The checked names.

        Raises:
            InvalidPricingValueError: If it is not a list, or a name is empty or longer than 80 characters.
        """
        if not isinstance(value, list):
            raise InvalidPricingValueError("attribute names", repr(value), "a list of attribute names")
        for key in value:
            if not isinstance(key, str) or not 0 < len(key) <= 80:
                raise InvalidPricingValueError("attribute name", repr(key), "a name of 1 to 80 characters")
        return value

    @field_validator("exclude", mode="before")
    def validate_exclude(cls, value: JsonValue) -> JsonValue:
        """Validate the raw pattern of the labels left out: a regular expression.

        Args:
            value (JsonValue): The raw pattern.

        Returns:
            JsonValue: The checked pattern.

        Raises:
            InvalidPricingValueError: If it is not a valid regular expression.
        """
        if not isinstance(value, str):
            raise InvalidPricingValueError("label pattern", repr(value), "a regular expression")
        try:
            re.compile(value)
        except re.error as e:
            raise InvalidPricingValueError("label pattern", value, f"a regular expression ({e})") from e
        return value
