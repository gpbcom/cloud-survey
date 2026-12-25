from __future__ import annotations

# Standard Library Imports.
import re
from typing import Dict, List

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

# First Party Imports.
from models.pricing.enums import ComparisonNameMode, ComparisonQualifier
from models.pricing.exception import InvalidPricingValueError


class ComparisonRules(BaseModel):
    """How the priced item of a price is read from its texts, to follow its history across its sources.

    Attributes:
        name_mode (ComparisonNameMode): Whether the item is named by its first machine or plan name, or by its label.
        name_fields (List[str]): The attributes of an API price read for its name, after its instance type.
        page_fields (List[str]): The attributes of a page price read for its name (its row label, its text label).
        strip (List[str]): The patterns removed from a name before it is read, e.g. `^standard_`.
        name_patterns (List[str]): The patterns of a name in a text, the name being their first group.
        reject (List[str]): The patterns of the names that name no item (e.g. a region code), skipped.
        label_with_table (bool): Whether a label names its item with the heading of its table (`label` mode).
        base_systems (List[str]): The operating systems meant when a page names none, e.g. `linux`.
        qualifier_fields (List[str]): The attributes of an API price read for its qualifiers.
        page_qualifier_fields (List[str]): The attributes of a page price read for its qualifiers.
        qualifiers (Dict[ComparisonQualifier, Dict[str, List[str]]]): For each qualifier, its values and the
            patterns stating each, the first value stated winning.

    Notes:
        A provider's rules override the default ones field by field, its qualifier values being added to the
        default ones (`PriceComparator`). Every pattern is matched without case.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    name_mode: ComparisonNameMode = Field(default=ComparisonNameMode.TOKEN, description="How an item is named.")
    name_fields: List[str] = Field(default_factory=list, description="The API attributes read for a name.")
    page_fields: List[str] = Field(default_factory=list, description="The page attributes read for a name.")
    strip: List[str] = Field(default_factory=list, description="The patterns removed from a name.")
    name_patterns: List[str] = Field(default_factory=list, description="The patterns of a name in a text.")
    reject: List[str] = Field(default_factory=list, description="The patterns of the names naming no item.")
    label_with_table: bool = Field(default=False, description="Whether a label is named with its table.")
    base_systems: List[str] = Field(default_factory=list, description="The systems meant when none is named.")
    qualifier_fields: List[str] = Field(default_factory=list, description="The API attributes of the qualifiers.")
    page_qualifier_fields: List[str] = Field(default_factory=list, description="The page attributes of qualifiers.")
    qualifiers: Dict[ComparisonQualifier, Dict[str, List[str]]] = Field(
        default_factory=dict, description="The values of each qualifier and their patterns."
    )

    @field_validator("strip", "name_patterns", "reject", mode="before")
    def validate_patterns(cls, value: JsonValue) -> JsonValue:
        """Validate the raw patterns of the names: a list of regular expressions.

        Args:
            value (JsonValue): The raw patterns.

        Returns:
            JsonValue: The checked patterns.

        Raises:
            InvalidPricingValueError: If it is not a list, or one is not a regular expression.
        """
        if not isinstance(value, list):
            raise InvalidPricingValueError("comparison patterns", repr(value), "a list of regular expressions")
        for pattern in value:
            try:
                re.compile(str(pattern))
            except re.error as e:
                raise InvalidPricingValueError("comparison pattern", str(pattern), f"a regular expression ({e})") from e
        return value

    @field_validator("qualifiers", mode="before")
    def validate_qualifiers(cls, value: JsonValue) -> JsonValue:
        """Validate the raw qualifier values: lower-case words, each stated by a list of regular expressions.

        Args:
            value (JsonValue): The raw qualifier values and their patterns, by qualifier.

        Returns:
            JsonValue: The checked qualifier values.

        Raises:
            InvalidPricingValueError: If a value is not a lower-case word, or a pattern not a regular expression.
        """
        if not isinstance(value, dict):
            raise InvalidPricingValueError("comparison qualifiers", repr(value), "a mapping of qualifiers")
        for values in value.values():
            if not isinstance(values, dict):
                raise InvalidPricingValueError("comparison qualifier", repr(values), "a mapping of values")
            for name, patterns in values.items():
                if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", str(name)):
                    raise InvalidPricingValueError("comparison qualifier", str(name), "a lower-case word")
                cls.validate_patterns(patterns)
        return value
