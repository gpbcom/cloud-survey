from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar, List, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from models.markets.exception import MarketsModelError
from models.markets.field_check import MarketFieldCheck, RawValue
from models.pricing.enums import FinOpsLever
from models.pricing.exception import InvalidConfigurationItemError


class ConfigurationItem(BaseModel):
    """An item of a configuration: the offer it uses, how much of it, and what it costs a month.

    Attributes:
        CHECK (ClassVar[MarketFieldCheck]): The checks of the raw fields.
        label (str): The item.
        offer (str): The offer used (its instance type or family).
        service (str): Its service.
        region (str): Its region.
        model (str): Its pricing model.
        quantity (float): How much of it a month, in the item's unit (or instances for a packed item).
        unit (str): The unit of the quantity.
        unit_usd (float): The price of a unit.
        cost_usd (float): What it costs a month.
        levers (List[FinOpsLever]): The FinOps levers its cost uses (spot, commitments, office hours, sustained use,
            negotiated discount, own licence, ARM, storage tiering), empty for a list price.
        baseline_usd (Optional[float]): What it costs a month without any lever (its cheapest on-demand, x86,
            licence-included, standard-storage offer, always on as its assumptions say), `None` when unknown.
    """

    CHECK: ClassVar[MarketFieldCheck] = MarketFieldCheck()

    model_config = ConfigDict(frozen=True, extra="forbid")

    label: str = Field(description="The item.")
    offer: str = Field(description="The offer used.")
    service: str = Field(default="", description="Its service.")
    region: str = Field(default="", description="Its region.")
    model: str = Field(default="on-demand", description="Its pricing model.")
    quantity: float = Field(description="How much of it.")
    unit: str = Field(default="", description="The unit of the quantity.")
    unit_usd: float = Field(description="The price of a unit.")
    cost_usd: float = Field(description="What it costs a month.")
    levers: List[FinOpsLever] = Field(default_factory=list, description="The FinOps levers its cost uses.")
    baseline_usd: Optional[float] = Field(default=None, description="What it costs a month without any lever.")

    @field_validator("label", mode="before")
    def validate_label(cls, value: RawValue) -> RawValue:
        """Validate the raw label: a text of 1 to 120 characters.

        Args:
            value (RawValue): The raw label.

        Returns:
            RawValue: The checked label.

        Raises:
            InvalidConfigurationItemError: If it is not a text of 1 to 120 characters.
        """
        try:
            return cls.CHECK.text(value, "label", 120)
        except MarketsModelError as e:
            raise InvalidConfigurationItemError("label", str(value), "a text of 1 to 120 characters") from e

    @field_validator("offer", mode="before")
    def validate_offer(cls, value: RawValue) -> RawValue:
        """Validate the raw offer: a text of 1 to 300 characters.

        Args:
            value (RawValue): The raw offer.

        Returns:
            RawValue: The checked offer.

        Raises:
            InvalidConfigurationItemError: If it is not a text of 1 to 300 characters.
        """
        try:
            return cls.CHECK.text(value, "offer", 300)
        except MarketsModelError as e:
            raise InvalidConfigurationItemError("offer", str(value), "a text of 1 to 300 characters") from e

    @field_validator("service", mode="before")
    def validate_service(cls, value: RawValue) -> RawValue:
        """Validate the raw service: a text of at most 300 characters.

        Args:
            value (RawValue): The raw service.

        Returns:
            RawValue: The checked service.

        Raises:
            InvalidConfigurationItemError: If it is not a text of at most 300 characters.
        """
        try:
            return cls.CHECK.text(value, "service", 300, minimum=0)
        except MarketsModelError as e:
            raise InvalidConfigurationItemError("service", str(value), "a text of at most 300 characters") from e

    @field_validator("region", mode="before")
    def validate_region(cls, value: RawValue) -> RawValue:
        """Validate the raw region: a text of at most 300 characters.

        Args:
            value (RawValue): The raw region.

        Returns:
            RawValue: The checked region.

        Raises:
            InvalidConfigurationItemError: If it is not a text of at most 300 characters.
        """
        try:
            return cls.CHECK.text(value, "region", 300, minimum=0)
        except MarketsModelError as e:
            raise InvalidConfigurationItemError("region", str(value), "a text of at most 300 characters") from e

    @field_validator("model", mode="before")
    def validate_model(cls, value: RawValue) -> RawValue:
        """Validate the raw model: a text of 1 to 30 characters.

        Args:
            value (RawValue): The raw model.

        Returns:
            RawValue: The checked model.

        Raises:
            InvalidConfigurationItemError: If it is not a text of 1 to 30 characters.
        """
        try:
            return cls.CHECK.text(value, "model", 30)
        except MarketsModelError as e:
            raise InvalidConfigurationItemError("model", str(value), "a text of 1 to 30 characters") from e

    @field_validator("quantity", mode="before")
    def validate_quantity(cls, value: RawValue) -> RawValue:
        """Validate the raw quantity: a number of at least 0.

        Args:
            value (RawValue): The raw quantity.

        Returns:
            RawValue: The checked quantity.

        Raises:
            InvalidConfigurationItemError: If it is not a number of at least 0.
        """
        try:
            return cls.CHECK.number(value, "quantity", 0)
        except MarketsModelError as e:
            raise InvalidConfigurationItemError("quantity", str(value), "a number of at least 0") from e

    @field_validator("unit", mode="before")
    def validate_unit(cls, value: RawValue) -> RawValue:
        """Validate the raw unit: a text of at most 40 characters.

        Args:
            value (RawValue): The raw unit.

        Returns:
            RawValue: The checked unit.

        Raises:
            InvalidConfigurationItemError: If it is not a text of at most 40 characters.
        """
        try:
            return cls.CHECK.text(value, "unit", 40, minimum=0)
        except MarketsModelError as e:
            raise InvalidConfigurationItemError("unit", str(value), "a text of at most 40 characters") from e

    @field_validator("unit_usd", mode="before")
    def validate_unit_usd(cls, value: RawValue) -> RawValue:
        """Validate the raw unit usd: a number of at least 0.

        Args:
            value (RawValue): The raw unit usd.

        Returns:
            RawValue: The checked unit usd.

        Raises:
            InvalidConfigurationItemError: If it is not a number of at least 0.
        """
        try:
            return cls.CHECK.number(value, "unit_usd", 0)
        except MarketsModelError as e:
            raise InvalidConfigurationItemError("unit_usd", str(value), "a number of at least 0") from e

    @field_validator("cost_usd", mode="before")
    def validate_cost_usd(cls, value: RawValue) -> RawValue:
        """Validate the raw cost usd: a number of at least 0.

        Args:
            value (RawValue): The raw cost usd.

        Returns:
            RawValue: The checked cost usd.

        Raises:
            InvalidConfigurationItemError: If it is not a number of at least 0.
        """
        try:
            return cls.CHECK.number(value, "cost_usd", 0)
        except MarketsModelError as e:
            raise InvalidConfigurationItemError("cost_usd", str(value), "a number of at least 0") from e

    @field_validator("levers", mode="before")
    def validate_levers(cls, value: RawValue) -> RawValue:
        """Validate the raw levers: a list of FinOps levers.

        Args:
            value (RawValue): The raw levers.

        Returns:
            RawValue: The checked levers.

        Raises:
            InvalidConfigurationItemError: If it is not a list of FinOps levers.
        """
        if value is None:
            return []
        known = [lever.value for lever in FinOpsLever]
        if not isinstance(value, (list, tuple)) or any(str(lever) not in known for lever in value):
            raise InvalidConfigurationItemError("levers", str(value), "a list of FinOps levers")
        return list(value)

    @field_validator("baseline_usd", mode="before")
    def validate_baseline_usd(cls, value: RawValue) -> RawValue:
        """Validate the raw baseline cost: a number of at least 0, or nothing.

        Args:
            value (RawValue): The raw baseline cost.

        Returns:
            RawValue: The checked baseline cost.

        Raises:
            InvalidConfigurationItemError: If it is not a number of at least 0.
        """
        try:
            return cls.CHECK.number(value, "baseline_usd", 0, optional=True)
        except MarketsModelError as e:
            raise InvalidConfigurationItemError("baseline_usd", str(value), "a number of at least 0") from e

    ############################
    # Publicly Exposed Methods #
    ############################

    def saved(self) -> float:
        """Get what the item's levers save a month.

        Returns:
            float: Its baseline cost less its cost, 0 when its baseline is unknown or it saves nothing.
        """
        return max(self.baseline_usd - self.cost_usd, 0.0) if self.baseline_usd is not None else 0.0
