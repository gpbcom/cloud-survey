from __future__ import annotations

# Standard Library Imports.
from itertools import pairwise
from typing import Dict, List

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.ecosystems.config.marketplace_pair import MarketplacePair
from models.ecosystems.exception import DuplicateEcosystemEntryError, InvalidEcosystemValueError


class EcosystemConfig(BaseModel):
    """The scope of the ecosystem-cooperation analysis, read from `conf/analysis/ecosystems.yaml`.

    Attributes:
        min_publishers (int): The fewest dated publishers a marketplace needs in a year to enter the yearly measures.
        first_year (int): The first year computed.
        legal_suffixes (List[str]): The words dropped from the end of a publisher name before comparing (`inc`,
            `gmbh`...), lower case.
        own_publishers (Dict[CloudProvider, List[str]]): The name prefixes of each provider's own publishers on its
            marketplace (lower case, legal suffixes dropped): they are not partners.
        excluded_categories (List[str]): The taxonomy categories left out of the precedence (no resource of their own).
        leaders (List[CloudProvider]): The leaders' marketplaces, for the share of publishers also listed there.
        platforms (List[CloudProvider]): The providers whose own launches are compared with their partners' listings.
        focus (List[CloudProvider]): The marketplaces of the shared-publisher matrix.
        pairs (List[MarketplacePair]): The pairs followed by year.
        doc_years (List[int]): The years shown in the tables of the document.
        labels (Dict[str, str]): The short name of each provider in the document.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    min_publishers: int = Field(default=25, ge=1, le=100000, description="The fewest dated publishers compared.")
    first_year: int = Field(default=2015, ge=1990, le=2100, description="The first year computed.")
    legal_suffixes: List[str] = Field(default_factory=list, description="The legal suffixes dropped from names.")
    own_publishers: Dict[CloudProvider, List[str]] = Field(
        default_factory=dict, description="The name prefixes of each provider's own publishers."
    )
    excluded_categories: List[str] = Field(default_factory=list, description="The categories left out.")
    leaders: List[CloudProvider] = Field(default_factory=list, description="The leaders' marketplaces.")
    platforms: List[CloudProvider] = Field(default_factory=list, description="The platforms compared.")
    focus: List[CloudProvider] = Field(default_factory=list, description="The marketplaces of the matrix.")
    pairs: List[MarketplacePair] = Field(default_factory=list, description="The pairs followed by year.")
    doc_years: List[int] = Field(default_factory=list, description="The years of the document tables.")
    labels: Dict[str, str] = Field(default_factory=dict, description="The short names in the document.")

    @field_validator("excluded_categories", "leaders", "platforms", "focus", mode="before")
    def validate_unique(cls, value: JsonValue) -> JsonValue:
        """Validate a raw list of names: each once.

        Args:
            value (JsonValue): The raw list.

        Returns:
            JsonValue: The list (checked by pydantic afterwards).

        Raises:
            DuplicateEcosystemEntryError: If a name is listed twice.
        """
        if isinstance(value, list):
            seen: List[str] = []
            for item in value:
                if str(item) in seen:
                    raise DuplicateEcosystemEntryError("name", str(item))
                seen.append(str(item))
        return value

    @field_validator("legal_suffixes", mode="before")
    def validate_legal_suffixes(cls, value: JsonValue) -> JsonValue:
        """Validate the raw legal suffixes: single lower-case words, each once.

        Args:
            value (JsonValue): The raw suffixes.

        Returns:
            JsonValue: The suffixes (checked by pydantic afterwards).

        Raises:
            InvalidEcosystemValueError: If a suffix is not one lower-case word.
            DuplicateEcosystemEntryError: If a suffix is listed twice.
        """
        if isinstance(value, list):
            seen: List[str] = []
            for item in value:
                text = str(item)
                if not text or text != text.lower() or len(text.split()) != 1:
                    raise InvalidEcosystemValueError("legal suffix", text, "one lower-case word")
                if text in seen:
                    raise DuplicateEcosystemEntryError("legal suffix", text)
                seen.append(text)
        return value

    @field_validator("own_publishers", mode="before")
    def validate_own_publishers(cls, value: JsonValue) -> JsonValue:
        """Validate the raw own-publisher prefixes: non-empty lower-case names.

        Args:
            value (JsonValue): The raw prefixes of each provider.

        Returns:
            JsonValue: The prefixes (checked by pydantic afterwards).

        Raises:
            InvalidEcosystemValueError: If a prefix is blank or not in lower case.
        """
        if isinstance(value, dict):
            for prefixes in value.values():
                for prefix in prefixes if isinstance(prefixes, list) else []:
                    text = str(prefix)
                    if not text.strip() or text != text.lower():
                        raise InvalidEcosystemValueError("own publisher", text, "a non-empty lower-case name")
        return value

    @field_validator("pairs", mode="before")
    def validate_pairs(cls, value: JsonValue) -> JsonValue:
        """Validate the raw pairs: two different marketplaces, each pair once.

        Args:
            value (JsonValue): The raw pairs.

        Returns:
            JsonValue: The pairs (validated by their model afterwards).

        Raises:
            InvalidEcosystemValueError: If a pair names one marketplace twice.
            DuplicateEcosystemEntryError: If a pair is listed twice.
        """
        if isinstance(value, list):
            seen: List[str] = []
            for item in value:
                if isinstance(item, dict):
                    provider, rival = str(item.get("provider")), str(item.get("rival"))
                    if provider == rival:
                        raise InvalidEcosystemValueError("pair", provider, "two different marketplaces")
                    key = f"{provider}->{rival}"
                    if key in seen:
                        raise DuplicateEcosystemEntryError("pair", key)
                    seen.append(key)
        return value

    @field_validator("doc_years", mode="before")
    def validate_doc_years(cls, value: JsonValue) -> JsonValue:
        """Validate the raw years of the document: increasing.

        Args:
            value (JsonValue): The raw years.

        Returns:
            JsonValue: The years (checked by pydantic afterwards).

        Raises:
            InvalidEcosystemValueError: If they are not increasing.
        """
        if isinstance(value, list):
            years: List[int] = [item for item in value if isinstance(item, int)]
            if len(years) == len(value) and any(later <= earlier for earlier, later in pairwise(years)):
                raise InvalidEcosystemValueError("document years", str(value), "strictly increasing years")
        return value

    ############################
    # Publicly Exposed Methods #
    ############################

    def label(self, provider: CloudProvider) -> str:
        """Name a provider in the document.

        Args:
            provider (CloudProvider): The provider.

        Returns:
            str: Its short name, its key when none is configured.
        """
        return self.labels.get(provider.value, provider.value)
