from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar, Dict, List, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.markets.exception import MarketsModelError
from models.markets.field_check import MarketFieldCheck, RawValue
from models.pricing.enums import ConfigurationKind, FinOpsLever, OptimisationMethod
from models.pricing.exception import InvalidConfigurationError
from models.pricing.optimise.configuration_item import ConfigurationItem


class Configuration(BaseModel):
    """A configuration of a use case's services at a provider: the offer of each item, and its cost a month.

    Attributes:
        CHECK (ClassVar[MarketFieldCheck]): The checks of the raw fields.
        provider (CloudProvider): The provider.
        kind (ConfigurationKind): What it stands for.
        rank (int): Its rank among the configurations found (1 the best).
        method (OptimisationMethod): How it was found.
        total_usd (float): What it costs a month, in US dollars (list prices, free tiers not applied).
        gap (float): How much dearer than the best, as a share (0.12 is 12 % dearer).
        items (List[ConfigurationItem]): The offer of each item.

    Notes:
        - `baseline` is what the configuration costs without any FinOps lever (each item's cheapest list price),
          `savings` what each lever saves of it: an item using several levers shares its saving between them.
    """

    CHECK: ClassVar[MarketFieldCheck] = MarketFieldCheck()

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: CloudProvider = Field(description="The provider.")
    kind: ConfigurationKind = Field(description="What it stands for.")
    rank: int = Field(default=1, description="Its rank.")
    method: OptimisationMethod = Field(default=OptimisationMethod.SEPARABLE, description="How it was found.")
    total_usd: float = Field(description="What it costs a month.")
    gap: float = Field(default=0.0, description="How much dearer than the best.")
    items: List[ConfigurationItem] = Field(default_factory=list, description="The offer of each item.")

    @field_validator("provider", mode="before")
    def validate_provider(cls, value: RawValue) -> RawValue:
        """Validate the raw provider: a cloud provider.

        Args:
            value (RawValue): The raw provider.

        Returns:
            RawValue: The checked provider.

        Raises:
            InvalidConfigurationError: If it is not a cloud provider.
        """
        try:
            return cls.CHECK.choice(value, "provider", [member.value for member in CloudProvider])
        except MarketsModelError as e:
            raise InvalidConfigurationError("provider", str(value), "a cloud provider") from e

    @field_validator("kind", mode="before")
    def validate_kind(cls, value: RawValue) -> RawValue:
        """Validate the raw kind: a configuration kind.

        Args:
            value (RawValue): The raw kind.

        Returns:
            RawValue: The checked kind.

        Raises:
            InvalidConfigurationError: If it is not a configuration kind.
        """
        try:
            return cls.CHECK.choice(value, "kind", [member.value for member in ConfigurationKind])
        except MarketsModelError as e:
            raise InvalidConfigurationError("kind", str(value), "a configuration kind") from e

    @field_validator("rank", mode="before")
    def validate_rank(cls, value: RawValue) -> RawValue:
        """Validate the raw rank: a whole number from 1.

        Args:
            value (RawValue): The raw rank.

        Returns:
            RawValue: The checked rank.

        Raises:
            InvalidConfigurationError: If it is not a whole number from 1.
        """
        try:
            return cls.CHECK.number(value, "rank", 1, 10000, integer=True)
        except MarketsModelError as e:
            raise InvalidConfigurationError("rank", str(value), "a whole number from 1") from e

    @field_validator("method", mode="before")
    def validate_method(cls, value: RawValue) -> RawValue:
        """Validate the raw method: an optimisation method.

        Args:
            value (RawValue): The raw method.

        Returns:
            RawValue: The checked method.

        Raises:
            InvalidConfigurationError: If it is not an optimisation method.
        """
        try:
            return cls.CHECK.choice(value, "method", [member.value for member in OptimisationMethod])
        except MarketsModelError as e:
            raise InvalidConfigurationError("method", str(value), "an optimisation method") from e

    @field_validator("total_usd", mode="before")
    def validate_total_usd(cls, value: RawValue) -> RawValue:
        """Validate the raw total usd: a number of at least 0.

        Args:
            value (RawValue): The raw total usd.

        Returns:
            RawValue: The checked total usd.

        Raises:
            InvalidConfigurationError: If it is not a number of at least 0.
        """
        try:
            return cls.CHECK.number(value, "total_usd", 0)
        except MarketsModelError as e:
            raise InvalidConfigurationError("total_usd", str(value), "a number of at least 0") from e

    @field_validator("gap", mode="before")
    def validate_gap(cls, value: RawValue) -> RawValue:
        """Validate the raw gap: a number.

        Args:
            value (RawValue): The raw gap.

        Returns:
            RawValue: The checked gap.

        Raises:
            InvalidConfigurationError: If it is not a number.
        """
        try:
            return cls.CHECK.number(value, "gap")
        except MarketsModelError as e:
            raise InvalidConfigurationError("gap", str(value), "a number") from e

    @field_validator("items", mode="before")
    def validate_items(cls, value: RawValue) -> RawValue:
        """Validate the raw items: a list of items.

        Args:
            value (RawValue): The raw items.

        Returns:
            RawValue: The checked items.

        Raises:
            InvalidConfigurationError: If it is not a list of items.
        """
        try:
            return [] if value is None else cls.CHECK.items(value, "items", "items")
        except MarketsModelError as e:
            raise InvalidConfigurationError("items", str(value), "a list of items") from e

    ############################
    # Publicly Exposed Methods #
    ############################

    def baseline(self) -> Optional[float]:
        """Get what the configuration costs without any FinOps lever.

        Returns:
            Optional[float]: The sum of the items' baselines, `None` when one is unknown.
        """
        baselines = [item.baseline_usd for item in self.items]
        return sum(value for value in baselines if value is not None) if all(v is not None for v in baselines) else None

    def savings(self) -> Dict[FinOpsLever, float]:
        """Get what each FinOps lever saves a month.

        Returns:
            Dict[FinOpsLever, float]: The saving of each lever used, in US dollars (an item's saving shared equally
                between its levers).
        """
        saved: Dict[FinOpsLever, float] = {}
        for item in self.items:
            amount = item.saved()
            for lever in item.levers:
                saved[lever] = saved.get(lever, 0.0) + amount / len(item.levers)
        return saved
