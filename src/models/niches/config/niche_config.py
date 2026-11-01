from __future__ import annotations

# Standard Library Imports.
from itertools import pairwise
from typing import Dict, List

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.niches.config.niche_pair import NichePair
from models.niches.exception import DuplicateNicheEntryError, InvalidNicheValueError


class NicheConfig(BaseModel):
    """The scope of the niche-dynamics analysis, read from `conf/analysis/niches.yaml`.

    Attributes:
        min_products (int): The fewest dated products a provider needs in a year to be compared that year.
        first_year (int): The first year computed.
        excluded_domains (List[str]): The taxonomy domains left out (no resource of their own).
        leaders (List[CloudProvider]): The providers whose mutual overlap is averaged in the market summary.
        focus (List[CloudProvider]): The providers of the breadth table of the document.
        pairs (List[NichePair]): The pairs followed by year.
        doc_years (List[int]): The years shown in the tables of the document.
        labels (Dict[str, str]): The short name of each provider in the document.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    min_products: int = Field(default=15, ge=2, le=1000, description="The fewest dated products compared.")
    first_year: int = Field(default=2010, ge=1990, le=2100, description="The first year computed.")
    excluded_domains: List[str] = Field(default_factory=list, description="The domains left out.")
    leaders: List[CloudProvider] = Field(default_factory=list, description="The leaders of the market summary.")
    focus: List[CloudProvider] = Field(default_factory=list, description="The providers of the breadth table.")
    pairs: List[NichePair] = Field(default_factory=list, description="The pairs followed by year.")
    doc_years: List[int] = Field(default_factory=list, description="The years of the document tables.")
    labels: Dict[str, str] = Field(default_factory=dict, description="The short names in the document.")

    @field_validator("excluded_domains", "leaders", "focus", mode="before")
    def validate_unique(cls, value: JsonValue) -> JsonValue:
        """Validate a raw list of names: each once.

        Args:
            value (JsonValue): The raw list.

        Returns:
            JsonValue: The list (checked by pydantic afterwards).

        Raises:
            DuplicateNicheEntryError: If a name is listed twice.
        """
        if isinstance(value, list):
            seen: List[str] = []
            for item in value:
                if str(item) in seen:
                    raise DuplicateNicheEntryError("name", str(item))
                seen.append(str(item))
        return value

    @field_validator("pairs", mode="before")
    def validate_pairs(cls, value: JsonValue) -> JsonValue:
        """Validate the raw pairs: two different providers, each pair once.

        Args:
            value (JsonValue): The raw pairs.

        Returns:
            JsonValue: The pairs (validated by their model afterwards).

        Raises:
            InvalidNicheValueError: If a pair names one provider twice.
            DuplicateNicheEntryError: If a pair is listed twice.
        """
        if isinstance(value, list):
            seen: List[str] = []
            for item in value:
                if isinstance(item, dict):
                    provider, rival = str(item.get("provider")), str(item.get("rival"))
                    if provider == rival:
                        raise InvalidNicheValueError("pair", provider, "two different providers")
                    key = f"{provider}<-{rival}"
                    if key in seen:
                        raise DuplicateNicheEntryError("pair", key)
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
            InvalidNicheValueError: If they are not increasing.
        """
        if isinstance(value, list):
            years: List[int] = [item for item in value if isinstance(item, int)]
            if len(years) == len(value) and any(later <= earlier for earlier, later in pairwise(years)):
                raise InvalidNicheValueError("document years", str(value), "strictly increasing years")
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
