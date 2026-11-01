from __future__ import annotations

# Standard Library Imports.
from datetime import date
from typing import List, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

# First Party Imports.
from models.cloud.enums import CloudProvider, PriceUnit
from models.pricing.enums import PriceLineMode
from models.pricing.exception import DuplicatePricingEntryError


class PriceEvolutionQuery(BaseModel):
    """What the price evolution chart draws: the providers and services picked, the unit and the equivalents.

    Attributes:
        providers (List[CloudProvider]): The providers picked, every provider when empty. Without service, each makes
            a line of its services of `category`. With equivalents, they are the providers whose equivalents are added.
        product_ids (List[int]): The services picked (catalogue products), a line each.
        category (Optional[str]): The taxonomy category of the provider lines, `None` for the configured default.
        unit (Optional[PriceUnit]): The unit compared, `None` for the most common unit of the services.
        regions (List[str]): The only regions read, every region when empty.
        on_demand (bool): Whether only on-demand prices are read (no spot, reserved or committed prices).
        mode (PriceLineMode): The monthly median of each service, or the prices of one service.
        equivalents (bool): Whether the equivalent services of the other providers are added (correspondences).
        partial (bool): Whether the partial correspondences are added too.
        since (Optional[date]): The first month drawn, `None` for the configured one.
        profile (Optional[str]): The usage profile priced instead of the services (one line per provider, its
            monthly cost), `None` to draw the services.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    providers: List[CloudProvider] = Field(default_factory=list, description="The providers picked.")
    product_ids: List[int] = Field(default_factory=list, description="The services picked.")
    category: Optional[str] = Field(default=None, min_length=1, max_length=200, description="The category.")
    unit: Optional[PriceUnit] = Field(default=None, description="The unit compared.")
    regions: List[str] = Field(default_factory=list, description="The only regions read.")
    on_demand: bool = Field(default=True, description="Whether only on-demand prices are read.")
    mode: PriceLineMode = Field(default=PriceLineMode.LIKE_FOR_LIKE, description="What a line shows.")
    equivalents: bool = Field(default=False, description="Whether the equivalent services are added.")
    partial: bool = Field(default=False, description="Whether the partial correspondences are added too.")
    since: Optional[date] = Field(default=None, description="The first month drawn.")
    profile: Optional[str] = Field(
        default=None, min_length=1, max_length=120, description="The usage profile priced instead of the services."
    )

    @field_validator("providers", "product_ids", "regions", mode="before")
    def validate_unique(cls, value: JsonValue) -> JsonValue:
        """Validate a raw list: each entry once.

        Args:
            value (JsonValue): The raw list.

        Returns:
            JsonValue: The list (validated by pydantic afterwards).

        Raises:
            DuplicatePricingEntryError: If an entry is listed twice.
        """
        seen: List[str] = []
        for item in value if isinstance(value, list) else []:
            if str(item) in seen:
                raise DuplicatePricingEntryError("entry", str(item))
            seen.append(str(item))
        return value
