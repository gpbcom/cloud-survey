from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar, Optional, Tuple

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from models.cloud.enums import CloudProvider, PriceModel
from models.markets.exception import MarketsModelError
from models.markets.field_check import MarketFieldCheck, RawValue
from models.pricing.exception import InvalidOfferCandidateError


class OfferCandidate(BaseModel):
    """An offer an item of a use case may use at a provider: a current price meeting its requirements.

    Attributes:
        CHECK (ClassVar[MarketFieldCheck]): The checks of the raw fields.
        FLEXIBLE (ClassVar[Tuple[str, ...]]): The pricing models billing only the hours used.
        label (str): The item it may serve.
        provider (CloudProvider): The provider.
        region (str): Its region (`global` for a price of every region).
        sku_key (str): Its price key.
        service (str): Its service.
        offer (str): What it is (its instance type, else its family), for people.
        vcpu (Optional[float]): Its vCPUs.
        memory_gib (Optional[float]): Its memory, in GiB.
        storage_gib (Optional[float]): Its storage, in GiB.
        model (str): Its pricing model (on-demand, reserved, savings-plan...).
        term (str): Its commitment term.
        usd (float): Its price, in US dollars per unit of the item (at today's exchange rate).
    """

    CHECK: ClassVar[MarketFieldCheck] = MarketFieldCheck()
    FLEXIBLE: ClassVar[Tuple[str, ...]] = (PriceModel.ON_DEMAND.value, PriceModel.SPOT.value)

    model_config = ConfigDict(frozen=True, extra="forbid")

    label: str = Field(description="The item it may serve.")
    provider: CloudProvider = Field(description="The provider.")
    region: str = Field(description="Its region.")
    sku_key: str = Field(description="Its price key.")
    service: str = Field(description="Its service.")
    offer: str = Field(default="", description="What it is.")
    vcpu: Optional[float] = Field(default=None, description="Its vCPUs.")
    memory_gib: Optional[float] = Field(default=None, description="Its memory.")
    storage_gib: Optional[float] = Field(default=None, description="Its storage.")
    model: str = Field(default="on-demand", description="Its pricing model.")
    term: str = Field(default="none", description="Its commitment term.")
    usd: float = Field(description="Its price.")

    @field_validator("label", mode="before")
    def validate_label(cls, value: RawValue) -> RawValue:
        """Validate the raw label: a text of 1 to 120 characters.

        Args:
            value (RawValue): The raw label.

        Returns:
            RawValue: The checked label.

        Raises:
            InvalidOfferCandidateError: If it is not a text of 1 to 120 characters.
        """
        try:
            return cls.CHECK.text(value, "label", 120)
        except MarketsModelError as e:
            raise InvalidOfferCandidateError("label", str(value), "a text of 1 to 120 characters") from e

    @field_validator("provider", mode="before")
    def validate_provider(cls, value: RawValue) -> RawValue:
        """Validate the raw provider: a cloud provider.

        Args:
            value (RawValue): The raw provider.

        Returns:
            RawValue: The checked provider.

        Raises:
            InvalidOfferCandidateError: If it is not a cloud provider.
        """
        try:
            return cls.CHECK.choice(value, "provider", [member.value for member in CloudProvider])
        except MarketsModelError as e:
            raise InvalidOfferCandidateError("provider", str(value), "a cloud provider") from e

    @field_validator("region", mode="before")
    def validate_region(cls, value: RawValue) -> RawValue:
        """Validate the raw region: a text of 1 to 300 characters.

        Args:
            value (RawValue): The raw region.

        Returns:
            RawValue: The checked region.

        Raises:
            InvalidOfferCandidateError: If it is not a text of 1 to 300 characters.
        """
        try:
            return cls.CHECK.text(value, "region", 300)
        except MarketsModelError as e:
            raise InvalidOfferCandidateError("region", str(value), "a text of 1 to 300 characters") from e

    @field_validator("sku_key", mode="before")
    def validate_sku_key(cls, value: RawValue) -> RawValue:
        """Validate the raw sku key: a text of 1 to 900 characters.

        Args:
            value (RawValue): The raw sku key.

        Returns:
            RawValue: The checked sku key.

        Raises:
            InvalidOfferCandidateError: If it is not a text of 1 to 900 characters.
        """
        try:
            return cls.CHECK.text(value, "sku_key", 900)
        except MarketsModelError as e:
            raise InvalidOfferCandidateError("sku_key", str(value), "a text of 1 to 900 characters") from e

    @field_validator("service", mode="before")
    def validate_service(cls, value: RawValue) -> RawValue:
        """Validate the raw service: a text of 1 to 300 characters.

        Args:
            value (RawValue): The raw service.

        Returns:
            RawValue: The checked service.

        Raises:
            InvalidOfferCandidateError: If it is not a text of 1 to 300 characters.
        """
        try:
            return cls.CHECK.text(value, "service", 300)
        except MarketsModelError as e:
            raise InvalidOfferCandidateError("service", str(value), "a text of 1 to 300 characters") from e

    @field_validator("offer", mode="before")
    def validate_offer(cls, value: RawValue) -> RawValue:
        """Validate the raw offer: a text of at most 300 characters.

        Args:
            value (RawValue): The raw offer.

        Returns:
            RawValue: The checked offer.

        Raises:
            InvalidOfferCandidateError: If it is not a text of at most 300 characters.
        """
        try:
            return cls.CHECK.text(value, "offer", 300, minimum=0)
        except MarketsModelError as e:
            raise InvalidOfferCandidateError("offer", str(value), "a text of at most 300 characters") from e

    @field_validator("vcpu", mode="before")
    def validate_vcpu(cls, value: RawValue) -> RawValue:
        """Validate the raw vcpu: a number of at least 0 or nothing.

        Args:
            value (RawValue): The raw vcpu.

        Returns:
            RawValue: The checked vcpu.

        Raises:
            InvalidOfferCandidateError: If it is not a number of at least 0 or nothing.
        """
        try:
            return cls.CHECK.number(value, "vcpu", 0, optional=True)
        except MarketsModelError as e:
            raise InvalidOfferCandidateError("vcpu", str(value), "a number of at least 0 or nothing") from e

    @field_validator("memory_gib", mode="before")
    def validate_memory_gib(cls, value: RawValue) -> RawValue:
        """Validate the raw memory gib: a number of at least 0 or nothing.

        Args:
            value (RawValue): The raw memory gib.

        Returns:
            RawValue: The checked memory gib.

        Raises:
            InvalidOfferCandidateError: If it is not a number of at least 0 or nothing.
        """
        try:
            return cls.CHECK.number(value, "memory_gib", 0, optional=True)
        except MarketsModelError as e:
            raise InvalidOfferCandidateError("memory_gib", str(value), "a number of at least 0 or nothing") from e

    @field_validator("storage_gib", mode="before")
    def validate_storage_gib(cls, value: RawValue) -> RawValue:
        """Validate the raw storage gib: a number of at least 0 or nothing.

        Args:
            value (RawValue): The raw storage gib.

        Returns:
            RawValue: The checked storage gib.

        Raises:
            InvalidOfferCandidateError: If it is not a number of at least 0 or nothing.
        """
        try:
            return cls.CHECK.number(value, "storage_gib", 0, optional=True)
        except MarketsModelError as e:
            raise InvalidOfferCandidateError("storage_gib", str(value), "a number of at least 0 or nothing") from e

    @field_validator("model", mode="before")
    def validate_model(cls, value: RawValue) -> RawValue:
        """Validate the raw model: a text of 1 to 30 characters.

        Args:
            value (RawValue): The raw model.

        Returns:
            RawValue: The checked model.

        Raises:
            InvalidOfferCandidateError: If it is not a text of 1 to 30 characters.
        """
        try:
            return cls.CHECK.text(value, "model", 30)
        except MarketsModelError as e:
            raise InvalidOfferCandidateError("model", str(value), "a text of 1 to 30 characters") from e

    @field_validator("term", mode="before")
    def validate_term(cls, value: RawValue) -> RawValue:
        """Validate the raw term: a text of 1 to 30 characters.

        Args:
            value (RawValue): The raw term.

        Returns:
            RawValue: The checked term.

        Raises:
            InvalidOfferCandidateError: If it is not a text of 1 to 30 characters.
        """
        try:
            return cls.CHECK.text(value, "term", 30)
        except MarketsModelError as e:
            raise InvalidOfferCandidateError("term", str(value), "a text of 1 to 30 characters") from e

    @field_validator("usd", mode="before")
    def validate_usd(cls, value: RawValue) -> RawValue:
        """Validate the raw usd: a number of at least 0.

        Args:
            value (RawValue): The raw usd.

        Returns:
            RawValue: The checked usd.

        Raises:
            InvalidOfferCandidateError: If it is not a number of at least 0.
        """
        try:
            return cls.CHECK.number(value, "usd", 0)
        except MarketsModelError as e:
            raise InvalidOfferCandidateError("usd", str(value), "a number of at least 0") from e

    ############################
    # Publicly Exposed Methods #
    ############################

    def committed(self) -> bool:
        """Say whether the offer bills a commitment (every hour of the term, used or not).

        Returns:
            bool: Whether its model is not on-demand nor spot.
        """
        return self.model not in self.FLEXIBLE

    def dominates(self, other: OfferCandidate) -> bool:
        """Say whether the offer is as cheap and as large as another, and better on one of them.

        Args:
            other (OfferCandidate): The other offer, of the same item, provider, region and model.

        Returns:
            bool: Whether the other one is never worth picking against this one (only offers knowing the same sizes
                compare: an unknown size may be larger).
        """
        sizes = [(self.vcpu, other.vcpu), (self.memory_gib, other.memory_gib), (self.storage_gib, other.storage_gib)]
        if any((mine is None) != (theirs is None) for mine, theirs in sizes):
            return False
        larger = all(theirs is None or (mine is not None and mine >= theirs) for mine, theirs in sizes)
        strictly = self.usd < other.usd or any(
            mine is not None and theirs is not None and mine > theirs for mine, theirs in sizes
        )
        return self.usd <= other.usd and larger and strictly
