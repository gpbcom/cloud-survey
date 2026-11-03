from __future__ import annotations

# Standard Library Imports.
import re
from decimal import Decimal

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationInfo, field_validator

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.pricing.exception import InvalidPricingValueError


class LiteratureFigure(BaseModel):
    """A yearly price change measured by a study (`literature` of the benchmark).

    Attributes:
        reference (str): The study, as cited (`[193]`).
        title (str): Its name in the report.
        link (str): The reference's anchor in the analysis documents.
        provider (CloudProvider): The provider measured.
        product (str): The stored service whose like-for-like line it is compared with.
        start_year (int): The first year it covers.
        end_year (int): The last year it covers.
        annual_change_pct (Decimal): The yearly change it measured, in percent.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    reference: str = Field(description="The study, as cited.")
    title: str = Field(min_length=1, max_length=200, description="Its name in the report.")
    link: str = Field(default="", max_length=300, description="The reference's anchor.")
    provider: CloudProvider = Field(description="The provider measured.")
    product: str = Field(min_length=1, max_length=300, description="The stored service compared.")
    start_year: int = Field(ge=2000, le=2100, description="The first year it covers.")
    end_year: int = Field(ge=2000, le=2100, description="The last year it covers.")
    annual_change_pct: Decimal = Field(gt=-100, lt=1000, description="The yearly change it measured.")

    @field_validator("reference", mode="before")
    def validate_reference(cls, value: JsonValue) -> JsonValue:
        """Validate the raw citation: a number in brackets.

        Args:
            value (JsonValue): The raw citation.

        Returns:
            JsonValue: The checked citation.

        Raises:
            InvalidPricingValueError: If it is not a bracketed number.
        """
        if not isinstance(value, str) or not re.fullmatch(r"\[[0-9]{1,4}\]", value):
            raise InvalidPricingValueError("study reference", repr(value), "a bracketed number such as [193]")
        return value

    @field_validator("end_year", mode="before")
    def validate_end_year(cls, value: JsonValue, info: ValidationInfo) -> JsonValue:
        """Validate the raw last year: a year not before the first one.

        Args:
            value (JsonValue): The raw last year.
            info (ValidationInfo): The fields validated before (the first year).

        Returns:
            JsonValue: The checked year.

        Raises:
            InvalidPricingValueError: If it is not a year, or is before the first year.
        """
        if not isinstance(value, int) or isinstance(value, bool):
            raise InvalidPricingValueError("last year", repr(value), "a year")
        start = info.data.get("start_year")
        if isinstance(start, int) and value < start:
            raise InvalidPricingValueError("last year", str(value), f"a year from {start}")
        return value
