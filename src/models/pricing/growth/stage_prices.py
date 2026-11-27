from __future__ import annotations

# Standard Library Imports.
from datetime import date
from typing import ClassVar, Dict, List

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

# First Party Imports.
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.markets.exception import MarketsModelError
from models.markets.field_check import MarketFieldCheck, RawValue
from models.pricing.exception import InvalidStagePricesError
from models.pricing.profiles.free_offer import FreeOffer


class StagePrices(BaseModel):
    """What a growth stage costs at a provider: its profile, item prices, free offers and service launches.

    Attributes:
        CHECK (ClassVar[MarketFieldCheck]): The checks of the raw fields.
        profile (UsageProfile): The usage profile of the stage.
        tables (Dict[str, Dict[str, Dict[date, float]]]): The price of each item by month, in US dollars per unit, by
            region (`global` for a price of every region) then item label.
        offers (List[FreeOffer]): The free quotas and credits of the provider applying to the profile.
        launches (Dict[str, date]): The first launch at the provider of a product of each item's concept, by item
            label (an item without known launch is left out).
    """

    CHECK: ClassVar[MarketFieldCheck] = MarketFieldCheck()

    model_config = ConfigDict(frozen=True, extra="forbid")

    profile: UsageProfile = Field(description="The usage profile of the stage.")
    tables: Dict[str, Dict[str, Dict[date, float]]] = Field(default_factory=dict, description="The item prices.")
    offers: List[FreeOffer] = Field(default_factory=list, description="The free offers applying to the profile.")
    launches: Dict[str, date] = Field(default_factory=dict, description="The launch of each item's services.")

    @field_validator("tables", mode="before")
    def validate_tables(cls, value: RawValue) -> RawValue:
        """Validate the raw tables: a mapping of regions to mappings of items to monthly prices.

        Args:
            value (RawValue): The raw tables.

        Returns:
            RawValue: The checked tables.

        Raises:
            InvalidStagePricesError: If it is not a mapping of regions to mappings of items.
        """
        if value is None:
            return {}
        if not isinstance(value, dict) or not all(isinstance(table, dict) for table in value.values()):
            raise InvalidStagePricesError("tables", str(value)[:120], "a mapping of regions to item prices")
        return value

    @field_validator("offers", mode="before")
    def validate_offers(cls, value: RawValue) -> RawValue:
        """Validate the raw offers: a list.

        Args:
            value (RawValue): The raw offers.

        Returns:
            RawValue: The checked offers.

        Raises:
            InvalidStagePricesError: If it is not a list.
        """
        try:
            return [] if value is None else cls.CHECK.items(value, "offers", "free offers")
        except MarketsModelError as e:
            raise InvalidStagePricesError("offers", str(value)[:120], "a list of free offers") from e

    @field_validator("launches", mode="before")
    def validate_launches(cls, value: RawValue) -> RawValue:
        """Validate the raw launches: a mapping of item labels to days.

        Args:
            value (RawValue): The raw launches.

        Returns:
            RawValue: The checked launches.

        Raises:
            InvalidStagePricesError: If it is not a mapping of texts to days.
        """
        if value is None:
            return {}
        if not isinstance(value, dict):
            raise InvalidStagePricesError("launches", str(value)[:120], "a mapping of item labels to days")
        try:
            launches: Dict[str, JsonValue] = {}
            for label, day in value.items():
                launch = cls.CHECK.day(day, "launch")
                launches[str(label)] = launch.isoformat() if launch is not None else None
            return launches
        except MarketsModelError as e:
            raise InvalidStagePricesError("launches", str(value)[:120], "a mapping of item labels to days") from e
