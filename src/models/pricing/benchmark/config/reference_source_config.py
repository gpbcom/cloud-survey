from __future__ import annotations

# Standard Library Imports.
import re
from datetime import date
from decimal import Decimal
from typing import Dict, List, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.pricing.enums import BenchmarkKind
from models.pricing.exception import InvalidPricingValueError


class ReferenceSourceConfig(BaseModel):
    """An outside price source of the benchmark (`sources` of `conf/prices/benchmark.yaml`).

    Attributes:
        kind (BenchmarkKind): What the source is.
        title (str): Its name in the report.
        urls (Dict[str, str]): Its files or endpoints, by name (`{region}` is filled per region).
        providers (Dict[str, CloudProvider]): The providers of the project, by the name the source gives them.
        licence (str): Its access and licence.
        credit (str): The credit line its licence asks for, if any.
        key_env (Optional[str]): The environment variable holding its API key, when it needs one.
        sample (int): The stored items asked one by one (the APIs priced item by item), 0 for none.
        regions (List[str]): The only regions read, every region when empty.
        require (Dict[str, str]): The values the fields of a row of the source must have to be read.
        exclude (str): A pattern of the labels of the source's rows left out (spot meters), none when empty.
        region_overrides (Dict[CloudProvider, str]): The stored region of a provider's prices, when the source gives
            another.
        hours_per_month (Decimal): The hours of a month of the source's monthly prices.
        query (str): The query template of a GraphQL source (`{item}` and `{region}` filled).
        since (Optional[date]): The first day a history is compared on.
        step_months (int): The months between two days compared, 0 for one day only.
        notes (List[str]): What the report says about the source.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: BenchmarkKind = Field(description="What the source is.")
    title: str = Field(min_length=1, max_length=200, description="Its name in the report.")
    urls: Dict[str, str] = Field(description="Its files or endpoints, by name.")
    providers: Dict[str, CloudProvider] = Field(default_factory=dict, description="The providers, by source name.")
    licence: str = Field(min_length=1, max_length=200, description="Its access and licence.")
    credit: str = Field(default="", max_length=300, description="The credit line its licence asks for.")
    key_env: Optional[str] = Field(default=None, description="The variable holding its API key.")
    sample: int = Field(default=0, ge=0, le=2000, description="The stored items asked one by one.")
    regions: List[str] = Field(default_factory=list, description="The only regions read.")
    require: Dict[str, str] = Field(default_factory=dict, description="The values a row must have.")
    exclude: str = Field(default="", max_length=300, description="A pattern of the labels left out.")
    region_overrides: Dict[CloudProvider, str] = Field(default_factory=dict, description="The stored regions.")
    hours_per_month: Decimal = Field(default=Decimal(730), gt=0, le=744, description="The hours of a month.")
    query: str = Field(default="", max_length=4000, description="The GraphQL query template.")
    since: Optional[date] = Field(default=None, description="The first day a history is compared on.")
    step_months: int = Field(default=0, ge=0, le=120, description="The months between two days compared.")
    notes: List[str] = Field(default_factory=list, description="What the report says about it.")

    @field_validator("urls", mode="before")
    def validate_urls(cls, value: JsonValue) -> JsonValue:
        """Validate the raw files of the source: at least one, each an `https://` URL or a repository path.

        Args:
            value (JsonValue): The raw URL of each file, by name.

        Returns:
            JsonValue: The checked URLs.

        Raises:
            InvalidPricingValueError: If it is not a non-empty mapping, or a URL is not a string of 1 to 500
                characters.
        """
        if not isinstance(value, dict) or not value:
            raise InvalidPricingValueError("source URLs", repr(value), "a non-empty mapping of names to URLs")
        for url in value.values():
            if not isinstance(url, str) or not 0 < len(url) <= 500 or " " in url:
                raise InvalidPricingValueError("source URL", repr(url), "a URL of 1 to 500 characters")
        return value

    @field_validator("key_env", mode="before")
    def validate_key_env(cls, value: JsonValue) -> JsonValue:
        """Validate the raw variable of the API key: upper-case letters, digits and underscores.

        Args:
            value (JsonValue): The raw variable name.

        Returns:
            JsonValue: The checked name.

        Raises:
            InvalidPricingValueError: If it is not an environment variable name.
        """
        if value is not None and not (isinstance(value, str) and re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", value)):
            raise InvalidPricingValueError("API key variable", repr(value), "an upper-case environment variable name")
        return value

    @field_validator("regions", mode="before")
    def validate_regions(cls, value: JsonValue) -> JsonValue:
        """Validate the raw regions read: region codes of 1 to 80 characters, each once.

        Args:
            value (JsonValue): The raw regions.

        Returns:
            JsonValue: The checked regions.

        Raises:
            InvalidPricingValueError: If it is not a list, or a region is empty, too long or repeated.
        """
        if not isinstance(value, list):
            raise InvalidPricingValueError("regions", repr(value), "a list of region codes")
        for region in value:
            if not isinstance(region, str) or not 0 < len(region.strip()) <= 80:
                raise InvalidPricingValueError("region", repr(region), "a region code of 1 to 80 characters")
        if len({str(region) for region in value}) != len(value):
            raise InvalidPricingValueError("regions", repr(value), "regions listed once")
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

    @field_validator("notes", mode="before")
    def validate_notes(cls, value: JsonValue) -> JsonValue:
        """Validate the raw notes of the report: sentences of 1 to 400 characters.

        Args:
            value (JsonValue): The raw notes.

        Returns:
            JsonValue: The checked notes.

        Raises:
            InvalidPricingValueError: If it is not a list, or a note is empty or longer than 400 characters.
        """
        if not isinstance(value, list):
            raise InvalidPricingValueError("source notes", repr(value), "a list of sentences")
        for note in value:
            if not isinstance(note, str) or not 0 < len(note.strip()) <= 400:
                raise InvalidPricingValueError("source note", repr(note), "a sentence of 1 to 400 characters")
        return value

    @field_validator("since", mode="before")
    def validate_since(cls, value: JsonValue) -> JsonValue:
        """Validate the raw first day compared: an ISO day from 2006 (the first cloud price lists).

        Args:
            value (JsonValue): The raw day.

        Returns:
            JsonValue: The checked day.

        Raises:
            InvalidPricingValueError: If it is not an ISO day from 2006 on.
        """
        if value is None or isinstance(value, date):
            return value
        if not isinstance(value, str) or not re.fullmatch(r"20[0-9]{2}-[0-9]{2}-[0-9]{2}", value) or value < "2006":
            raise InvalidPricingValueError("first day", repr(value), "an ISO day from 2006 on")
        return value
