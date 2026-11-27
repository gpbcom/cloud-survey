from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from models.cloud.enums import CloudProvider, FreeTierKind
from models.markets.exception import MarketsModelError
from models.markets.field_check import MarketFieldCheck, RawValue
from models.pricing.exception import InvalidFreeOfferError


class FreeOffer(BaseModel):
    """A free tier or sign-up credit of a provider, as it applies to a workload.

    Attributes:
        CHECK (ClassVar[MarketFieldCheck]): The checks of the raw fields.
        provider (CloudProvider): The provider.
        kind (FreeTierKind): The kind of offer.
        label (Optional[str]): The item a free quota applies to, `None` for a credit (it pays any item).
        quantity (float): The quantity free a month, in the unit of the item (a quota).
        usd (float): The credit, in US dollars (a sign-up credit).
        days (Optional[int]): How long it lasts from the account's opening, in days, `None` without end.
        service (str): The service it is offered on.
    """

    CHECK: ClassVar[MarketFieldCheck] = MarketFieldCheck()

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: CloudProvider = Field(description="The provider.")
    kind: FreeTierKind = Field(description="The kind of offer.")
    label: Optional[str] = Field(default=None, description="The item it applies to.")
    quantity: float = Field(default=0.0, description="The quantity free a month.")
    usd: float = Field(default=0.0, description="The credit.")
    days: Optional[int] = Field(default=None, description="How long it lasts.")
    service: str = Field(default="", description="The service it is offered on.")

    @field_validator("provider", mode="before")
    def validate_provider(cls, value: RawValue) -> RawValue:
        """Validate the raw provider: a cloud provider.

        Args:
            value (RawValue): The raw provider.

        Returns:
            RawValue: The checked provider.

        Raises:
            InvalidFreeOfferError: If it is not a cloud provider.
        """
        try:
            return cls.CHECK.choice(value, "provider", [member.value for member in CloudProvider])
        except MarketsModelError as e:
            raise InvalidFreeOfferError("provider", str(value), "a cloud provider") from e

    @field_validator("kind", mode="before")
    def validate_kind(cls, value: RawValue) -> RawValue:
        """Validate the raw kind: a free tier kind.

        Args:
            value (RawValue): The raw kind.

        Returns:
            RawValue: The checked kind.

        Raises:
            InvalidFreeOfferError: If it is not a free tier kind.
        """
        try:
            return cls.CHECK.choice(value, "kind", [member.value for member in FreeTierKind])
        except MarketsModelError as e:
            raise InvalidFreeOfferError("kind", str(value), "a free tier kind") from e

    @field_validator("label", mode="before")
    def validate_label(cls, value: RawValue) -> RawValue:
        """Validate the raw label: a text of 1 to 120 characters or nothing.

        Args:
            value (RawValue): The raw label.

        Returns:
            RawValue: The checked label.

        Raises:
            InvalidFreeOfferError: If it is not a text of 1 to 120 characters or nothing.
        """
        try:
            return cls.CHECK.text(value, "label", 120, optional=True)
        except MarketsModelError as e:
            raise InvalidFreeOfferError("label", str(value), "a text of 1 to 120 characters or nothing") from e

    @field_validator("quantity", mode="before")
    def validate_quantity(cls, value: RawValue) -> RawValue:
        """Validate the raw quantity: a number of at least 0.

        Args:
            value (RawValue): The raw quantity.

        Returns:
            RawValue: The checked quantity.

        Raises:
            InvalidFreeOfferError: If it is not a number of at least 0.
        """
        try:
            return cls.CHECK.number(value, "quantity", 0)
        except MarketsModelError as e:
            raise InvalidFreeOfferError("quantity", str(value), "a number of at least 0") from e

    @field_validator("usd", mode="before")
    def validate_usd(cls, value: RawValue) -> RawValue:
        """Validate the raw usd: a number of at least 0.

        Args:
            value (RawValue): The raw usd.

        Returns:
            RawValue: The checked usd.

        Raises:
            InvalidFreeOfferError: If it is not a number of at least 0.
        """
        try:
            return cls.CHECK.number(value, "usd", 0)
        except MarketsModelError as e:
            raise InvalidFreeOfferError("usd", str(value), "a number of at least 0") from e

    @field_validator("days", mode="before")
    def validate_days(cls, value: RawValue) -> RawValue:
        """Validate the raw days: a whole number of days or nothing.

        Args:
            value (RawValue): The raw days.

        Returns:
            RawValue: The checked days.

        Raises:
            InvalidFreeOfferError: If it is not a whole number of days or nothing.
        """
        try:
            return cls.CHECK.number(value, "days", 1, 36500, integer=True, optional=True)
        except MarketsModelError as e:
            raise InvalidFreeOfferError("days", str(value), "a whole number of days or nothing") from e

    @field_validator("service", mode="before")
    def validate_service(cls, value: RawValue) -> RawValue:
        """Validate the raw service: a text of at most 300 characters.

        Args:
            value (RawValue): The raw service.

        Returns:
            RawValue: The checked service.

        Raises:
            InvalidFreeOfferError: If it is not a text of at most 300 characters.
        """
        try:
            return cls.CHECK.text(value, "service", 300, minimum=0)
        except MarketsModelError as e:
            raise InvalidFreeOfferError("service", str(value), "a text of at most 300 characters") from e

    ############################
    # Publicly Exposed Methods #
    ############################

    def active(self, day: int) -> bool:
        """Say whether the offer still applies a number of days after the account opened.

        Args:
            day (int): The days since the account opened.

        Returns:
            bool: Whether it applies.
        """
        return self.days is None or day < self.days
