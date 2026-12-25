from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar, List, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from models.markets.exception import MarketsModelError
from models.markets.field_check import MarketFieldCheck, RawValue
from models.pricing.exception import InvalidItemDemandError
from models.pricing.optimise.offer_candidate import OfferCandidate


class ItemDemand(BaseModel):
    """What an item of a use case needs a month at a provider, and the offers it may use.

    Attributes:
        CHECK (ClassVar[MarketFieldCheck]): The checks of the raw fields.
        label (str): The item.
        unit (str): Its unit.
        quantity (float): The quantity billed a month, in its unit (the usage assumptions and billing rule applied).
        packed (bool): Whether it may use several instances of any shape.
        hours_each (float): The hours an instance runs a month.
        instances (float): The instances of its minimums it needs (a packed item).
        vcpu (Optional[float]): The vCPUs of an instance needed.
        memory_gib (Optional[float]): The memory of an instance needed.
        candidates (List[OfferCandidate]): The offers it may use (at their discounted price).
        scheduled (bool): Whether office hours shortened its hours (lever `schedule`).
        baseline_usd (Optional[float]): What it costs a month without any lever (its cheapest list price, always on
            as its assumptions say), `None` when it has no offer without lever.

    Notes:
        A packed item (machines with a vCPU or memory minimum, billed per hour) may use several instances of
        any shape whose vCPUs and memory sum to those of the instances it needs. Any other item uses one offer.
    """

    CHECK: ClassVar[MarketFieldCheck] = MarketFieldCheck()

    model_config = ConfigDict(frozen=True, extra="forbid")

    label: str = Field(description="The item.")
    unit: str = Field(description="Its unit.")
    quantity: float = Field(description="The quantity billed a month.")
    packed: bool = Field(default=False, description="Whether it may use several instances of any shape.")
    hours_each: float = Field(default=730.0, description="The hours an instance runs a month.")
    instances: float = Field(default=0.0, description="The instances it needs.")
    vcpu: Optional[float] = Field(default=None, description="The vCPUs of an instance needed.")
    memory_gib: Optional[float] = Field(default=None, description="The memory of an instance needed.")
    candidates: List[OfferCandidate] = Field(default_factory=list, description="The offers it may use.")
    scheduled: bool = Field(default=False, description="Whether office hours shortened its hours.")
    baseline_usd: Optional[float] = Field(default=None, description="What it costs a month without any lever.")

    @field_validator("label", mode="before")
    def validate_label(cls, value: RawValue) -> RawValue:
        """Validate the raw label: a text of 1 to 120 characters.

        Args:
            value (RawValue): The raw label.

        Returns:
            RawValue: The checked label.

        Raises:
            InvalidItemDemandError: If it is not a text of 1 to 120 characters.
        """
        try:
            return cls.CHECK.text(value, "label", 120)
        except MarketsModelError as e:
            raise InvalidItemDemandError("label", str(value), "a text of 1 to 120 characters") from e

    @field_validator("unit", mode="before")
    def validate_unit(cls, value: RawValue) -> RawValue:
        """Validate the raw unit: a text of 1 to 40 characters.

        Args:
            value (RawValue): The raw unit.

        Returns:
            RawValue: The checked unit.

        Raises:
            InvalidItemDemandError: If it is not a text of 1 to 40 characters.
        """
        try:
            return cls.CHECK.text(value, "unit", 40)
        except MarketsModelError as e:
            raise InvalidItemDemandError("unit", str(value), "a text of 1 to 40 characters") from e

    @field_validator("quantity", mode="before")
    def validate_quantity(cls, value: RawValue) -> RawValue:
        """Validate the raw quantity: a number of at least 0.

        Args:
            value (RawValue): The raw quantity.

        Returns:
            RawValue: The checked quantity.

        Raises:
            InvalidItemDemandError: If it is not a number of at least 0.
        """
        try:
            return cls.CHECK.number(value, "quantity", 0)
        except MarketsModelError as e:
            raise InvalidItemDemandError("quantity", str(value), "a number of at least 0") from e

    @field_validator("packed", mode="before")
    def validate_packed(cls, value: RawValue) -> RawValue:
        """Validate the raw packed: a flag.

        Args:
            value (RawValue): The raw packed.

        Returns:
            RawValue: The checked packed.

        Raises:
            InvalidItemDemandError: If it is not a flag.
        """
        try:
            return cls.CHECK.flag(value, "packed")
        except MarketsModelError as e:
            raise InvalidItemDemandError("packed", str(value), "a flag") from e

    @field_validator("hours_each", mode="before")
    def validate_hours_each(cls, value: RawValue) -> RawValue:
        """Validate the raw hours each: a number of at least 0.

        Args:
            value (RawValue): The raw hours each.

        Returns:
            RawValue: The checked hours each.

        Raises:
            InvalidItemDemandError: If it is not a number of at least 0.
        """
        try:
            return cls.CHECK.number(value, "hours_each", 0)
        except MarketsModelError as e:
            raise InvalidItemDemandError("hours_each", str(value), "a number of at least 0") from e

    @field_validator("instances", mode="before")
    def validate_instances(cls, value: RawValue) -> RawValue:
        """Validate the raw instances: a number of at least 0.

        Args:
            value (RawValue): The raw instances.

        Returns:
            RawValue: The checked instances.

        Raises:
            InvalidItemDemandError: If it is not a number of at least 0.
        """
        try:
            return cls.CHECK.number(value, "instances", 0)
        except MarketsModelError as e:
            raise InvalidItemDemandError("instances", str(value), "a number of at least 0") from e

    @field_validator("vcpu", mode="before")
    def validate_vcpu(cls, value: RawValue) -> RawValue:
        """Validate the raw vcpu: a number of at least 0 or nothing.

        Args:
            value (RawValue): The raw vcpu.

        Returns:
            RawValue: The checked vcpu.

        Raises:
            InvalidItemDemandError: If it is not a number of at least 0 or nothing.
        """
        try:
            return cls.CHECK.number(value, "vcpu", 0, optional=True)
        except MarketsModelError as e:
            raise InvalidItemDemandError("vcpu", str(value), "a number of at least 0 or nothing") from e

    @field_validator("memory_gib", mode="before")
    def validate_memory_gib(cls, value: RawValue) -> RawValue:
        """Validate the raw memory gib: a number of at least 0 or nothing.

        Args:
            value (RawValue): The raw memory gib.

        Returns:
            RawValue: The checked memory gib.

        Raises:
            InvalidItemDemandError: If it is not a number of at least 0 or nothing.
        """
        try:
            return cls.CHECK.number(value, "memory_gib", 0, optional=True)
        except MarketsModelError as e:
            raise InvalidItemDemandError("memory_gib", str(value), "a number of at least 0 or nothing") from e

    @field_validator("candidates", mode="before")
    def validate_candidates(cls, value: RawValue) -> RawValue:
        """Validate the raw candidates: a list of offers.

        Args:
            value (RawValue): The raw candidates.

        Returns:
            RawValue: The checked candidates.

        Raises:
            InvalidItemDemandError: If it is not a list of offers.
        """
        try:
            return [] if value is None else cls.CHECK.items(value, "candidates", "offers")
        except MarketsModelError as e:
            raise InvalidItemDemandError("candidates", str(value), "a list of offers") from e

    @field_validator("scheduled", mode="before")
    def validate_scheduled(cls, value: RawValue) -> RawValue:
        """Validate the raw scheduled flag: a flag.

        Args:
            value (RawValue): The raw scheduled flag.

        Returns:
            RawValue: The checked flag.

        Raises:
            InvalidItemDemandError: If it is not a flag.
        """
        try:
            return cls.CHECK.flag(value, "scheduled")
        except MarketsModelError as e:
            raise InvalidItemDemandError("scheduled", str(value), "a flag") from e

    @field_validator("baseline_usd", mode="before")
    def validate_baseline_usd(cls, value: RawValue) -> RawValue:
        """Validate the raw baseline cost: a number of at least 0, or nothing.

        Args:
            value (RawValue): The raw baseline cost.

        Returns:
            RawValue: The checked baseline cost.

        Raises:
            InvalidItemDemandError: If it is not a number of at least 0.
        """
        try:
            return cls.CHECK.number(value, "baseline_usd", 0, optional=True)
        except MarketsModelError as e:
            raise InvalidItemDemandError("baseline_usd", str(value), "a number of at least 0") from e
