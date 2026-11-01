from __future__ import annotations

# Standard Library Imports.
from typing import Dict, List

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.pricing.comparison.comparison_rules import ComparisonRules
from models.pricing.exception import InvalidPricingValueError


class ComparisonCatalog(BaseModel):
    """The rules reading the priced items of the prices (`conf/prices/comparison/`), and where the pages price.

    Attributes:
        defaults (ComparisonRules): The rules of every provider.
        providers (Dict[CloudProvider, ComparisonRules]): The rules of a provider overriding the default ones.
        page_regions (Dict[CloudProvider, str]): The region a provider's pricing pages show by default (an archived
            page price is that of this region), none when its prices are the same everywhere.
        unkeyed_apis (List[CloudProvider]): The providers whose API prices get no stored key although they have
            archived pages (their archived price lists share the live keys already).

    Notes:
        A page price compared to an API price is taken in the region its page shows, so that the chained history
        compares like regions where the archive ends.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    defaults: ComparisonRules = Field(default_factory=ComparisonRules, description="The rules of every provider.")
    providers: Dict[CloudProvider, ComparisonRules] = Field(
        default_factory=dict, description="The rules of a provider."
    )
    page_regions: Dict[CloudProvider, str] = Field(default_factory=dict, description="The regions the pages show.")
    unkeyed_apis: List[CloudProvider] = Field(default_factory=list, description="The API prices left without key.")

    @field_validator("page_regions", mode="before")
    def validate_page_regions(cls, value: JsonValue) -> JsonValue:
        """Validate the raw page regions: region codes of 1 to 80 characters, by provider.

        Args:
            value (JsonValue): The raw region of each provider's pages.

        Returns:
            JsonValue: The checked regions.

        Raises:
            InvalidPricingValueError: If it is not a mapping, or a region is empty or longer than 80 characters.
        """
        if not isinstance(value, dict):
            raise InvalidPricingValueError("page regions", repr(value), "a mapping of providers to regions")
        for region in value.values():
            if not isinstance(region, str) or not 0 < len(region.strip()) <= 80:
                raise InvalidPricingValueError("page region", repr(region), "a region code of 1 to 80 characters")
        return value
