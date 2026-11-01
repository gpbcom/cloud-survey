from __future__ import annotations

# Standard Library Imports.
from decimal import Decimal
from typing import ClassVar, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from models.cloud.enums import CloudProvider, FreeOfferOrigin, PriceUnit
from models.cloud.prices.exception import (
    InvalidConditionsError,
    InvalidKindError,
    InvalidOriginError,
    InvalidPeriodError,
    InvalidProviderError,
    InvalidQuantityError,
    InvalidServiceError,
    InvalidSourceUrlError,
    InvalidUnitError,
    PriceCheckError,
)
from models.cloud.prices.price_field_check import PriceFieldCheck, RawValue


class FreeOffer(BaseModel):
    """A free offer of a service, in the free-tier atlas: a free tier, a free price tier or a free statement.

    Attributes:
        CHECK (ClassVar[PriceFieldCheck]): The checks of the raw fields (each field raises its own error).
        provider (CloudProvider): The cloud provider.
        service (str): The service or product.
        kind (str): What kind of offer it is (a free tier kind, or a price model).
        quantity (Optional[Decimal]): How much is free, if counted.
        unit (Optional[PriceUnit]): The unit of the quantity.
        period (Optional[str]): Per what it renews.
        conditions (Optional[str]): Its conditions or the statement reason.
        source_url (str): Where it was read.
        origin (FreeOfferOrigin): Where the offer comes from.

    Notes:
        The atlas gathers the three origins so that a service shows every way it can be used for free.
    """

    CHECK: ClassVar[PriceFieldCheck] = PriceFieldCheck()

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: CloudProvider = Field(description="The cloud provider.")
    service: str = Field(description="The service or product.")
    kind: str = Field(description="What kind of offer it is (a free tier kind, or a price model).")
    quantity: Optional[Decimal] = Field(default=None, description="How much is free, if counted.")
    unit: Optional[PriceUnit] = Field(default=None, description="The unit of the quantity.")
    period: Optional[str] = Field(default=None, description="Per what it renews.")
    conditions: Optional[str] = Field(default=None, description="Its conditions or the statement reason.")
    source_url: str = Field(description="Where it was read.")
    origin: FreeOfferOrigin = Field(description="Where the offer comes from.")

    @field_validator("provider", mode="before")
    def validate_provider(cls, value: RawValue) -> RawValue:
        """Validate the raw the cloud provider: a `CloudProvider` value.

        Args:
            value (RawValue): The raw value.

        Returns:
            RawValue: The checked value.

        Raises:
            InvalidProviderError: If it is not a `CloudProvider` value.
        """
        try:
            return cls.CHECK.choice(value, [member.value for member in CloudProvider])
        except PriceCheckError as e:
            raise InvalidProviderError(e.value, e.expected) from e

    @field_validator("service", mode="before")
    def validate_service(cls, value: RawValue) -> RawValue:
        """Validate the raw the service or product: a text of 1 to 300 characters.

        Args:
            value (RawValue): The raw value.

        Returns:
            RawValue: The checked value.

        Raises:
            InvalidServiceError: If it is not a text of 1 to 300 characters.
        """
        try:
            return cls.CHECK.text(value, 300)
        except PriceCheckError as e:
            raise InvalidServiceError(e.value, e.expected) from e

    @field_validator("kind", mode="before")
    def validate_kind(cls, value: RawValue) -> RawValue:
        """Validate the raw what kind of offer it is (a free tier kind, or a price model): a text of 1 to 60 characters.

        Args:
            value (RawValue): The raw value.

        Returns:
            RawValue: The checked value.

        Raises:
            InvalidKindError: If it is not a text of 1 to 60 characters.
        """
        try:
            return cls.CHECK.text(value, 60)
        except PriceCheckError as e:
            raise InvalidKindError(e.value, e.expected) from e

    @field_validator("quantity", mode="before")
    def validate_quantity(cls, value: RawValue) -> RawValue:
        """Validate the raw how much is free, if counted: a number or nothing.

        Args:
            value (RawValue): The raw value.

        Returns:
            RawValue: The checked value.

        Raises:
            InvalidQuantityError: If it is not a number or nothing.
        """
        try:
            return cls.CHECK.number(value, optional=True)
        except PriceCheckError as e:
            raise InvalidQuantityError(e.value, e.expected) from e

    @field_validator("unit", mode="before")
    def validate_unit(cls, value: RawValue) -> RawValue:
        """Validate the raw the unit of the quantity: a `PriceUnit` value or nothing.

        Args:
            value (RawValue): The raw value.

        Returns:
            RawValue: The checked value.

        Raises:
            InvalidUnitError: If it is not a `PriceUnit` value or nothing.
        """
        try:
            return cls.CHECK.choice(value, [member.value for member in PriceUnit], optional=True)
        except PriceCheckError as e:
            raise InvalidUnitError(e.value, e.expected) from e

    @field_validator("period", mode="before")
    def validate_period(cls, value: RawValue) -> RawValue:
        """Validate the raw per what it renews: a text of 1 to 80 characters or nothing.

        Args:
            value (RawValue): The raw value.

        Returns:
            RawValue: The checked value.

        Raises:
            InvalidPeriodError: If it is not a text of 1 to 80 characters or nothing.
        """
        try:
            return cls.CHECK.text(value, 80, optional=True)
        except PriceCheckError as e:
            raise InvalidPeriodError(e.value, e.expected) from e

    @field_validator("conditions", mode="before")
    def validate_conditions(cls, value: RawValue) -> RawValue:
        """Validate the raw its conditions or the statement reason: a text of 1 to 2000 characters or nothing.

        Args:
            value (RawValue): The raw value.

        Returns:
            RawValue: The checked value.

        Raises:
            InvalidConditionsError: If it is not a text of 1 to 2000 characters or nothing.
        """
        try:
            return cls.CHECK.text(value, 2000, optional=True)
        except PriceCheckError as e:
            raise InvalidConditionsError(e.value, e.expected) from e

    @field_validator("source_url", mode="before")
    def validate_source_url(cls, value: RawValue) -> RawValue:
        """Validate the raw where it was read: an http(s) URL.

        Args:
            value (RawValue): The raw value.

        Returns:
            RawValue: The checked value.

        Raises:
            InvalidSourceUrlError: If it is not an http(s) URL.
        """
        try:
            return cls.CHECK.url(value)
        except PriceCheckError as e:
            raise InvalidSourceUrlError(e.value, e.expected) from e

    @field_validator("origin", mode="before")
    def validate_origin(cls, value: RawValue) -> RawValue:
        """Validate the raw where the offer comes from: a `FreeOfferOrigin` value.

        Args:
            value (RawValue): The raw value.

        Returns:
            RawValue: The checked value.

        Raises:
            InvalidOriginError: If it is not a `FreeOfferOrigin` value.
        """
        try:
            return cls.CHECK.choice(value, [member.value for member in FreeOfferOrigin])
        except PriceCheckError as e:
            raise InvalidOriginError(e.value, e.expected) from e
