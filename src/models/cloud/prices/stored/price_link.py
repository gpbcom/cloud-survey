from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.cloud.prices.exception import (
    InvalidDetailError,
    InvalidIdError,
    InvalidProductIdError,
    InvalidProviderError,
    InvalidServiceError,
    InvalidSourceUrlError,
    PriceCheckError,
)
from models.cloud.prices.price_field_check import PriceFieldCheck, RawValue


class PriceLink(BaseModel):
    """The catalogue product a priced service stands for: every current price of the service, source and detail.

    Attributes:
        CHECK (ClassVar[PriceFieldCheck]): The checks of the raw fields (each field raises its own error).
        id (Optional[int]): The row identifier, set when it is written.
        provider (CloudProvider): The cloud provider.
        service (str): The service, as its prices name it.
        source_url (str): The source of its prices.
        detail (str): The product detail of its prices (their `productName` attribute), empty when they have none.
        product_id (int): The catalogue product.

    Notes:
        A link stands for every price of its service, source and detail, so linking a service of millions of
        prices (AWS EC2) writes one row. A price linked by its row (`row_links` of a coverage catalogue, or a price
        written for a product by a person) keeps its own product. The service, source and detail are kept as the
        prices hold them (only checked), since they are compared as they are.
    """

    CHECK: ClassVar[PriceFieldCheck] = PriceFieldCheck()

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: Optional[int] = Field(default=None, description="The row identifier.")
    provider: CloudProvider = Field(description="The cloud provider.")
    service: str = Field(description="The service, as its prices name it.")
    source_url: str = Field(description="The source of its prices.")
    detail: str = Field(default="", description="The product detail of its prices, empty when they have none.")
    product_id: int = Field(description="The catalogue product.")

    @field_validator("id", mode="before")
    def validate_id(cls, value: RawValue) -> RawValue:
        """Validate the raw row identifier: a whole number above 0, or nothing.

        Args:
            value (RawValue): The raw row identifier.

        Returns:
            RawValue: The checked row identifier.

        Raises:
            InvalidIdError: If it is not a whole number above 0, or nothing.
        """
        try:
            return cls.CHECK.whole(value, positive=True, optional=True)
        except PriceCheckError as e:
            raise InvalidIdError(e.value, e.expected) from e

    @field_validator("provider", mode="before")
    def validate_provider(cls, value: RawValue) -> RawValue:
        """Validate the raw cloud provider: a `CloudProvider` value.

        Args:
            value (RawValue): The raw cloud provider.

        Returns:
            RawValue: The checked cloud provider.

        Raises:
            InvalidProviderError: If it is not a `CloudProvider` value.
        """
        try:
            return cls.CHECK.choice(value, [member.value for member in CloudProvider])
        except PriceCheckError as e:
            raise InvalidProviderError(e.value, e.expected) from e

    @field_validator("service", mode="before")
    def validate_service(cls, value: RawValue) -> RawValue:
        """Validate the raw service: a text of 1 to 300 characters, kept as it is.

        Args:
            value (RawValue): The raw service.

        Returns:
            RawValue: The service, unchanged.

        Raises:
            InvalidServiceError: If it is not a text of 1 to 300 characters.
        """
        try:
            cls.CHECK.text(value, 300, collapse=False)
        except PriceCheckError as e:
            raise InvalidServiceError(e.value, e.expected) from e
        return value

    @field_validator("source_url", mode="before")
    def validate_source_url(cls, value: RawValue) -> RawValue:
        """Validate the raw source URL: an http or https URL, kept as it is.

        Args:
            value (RawValue): The raw source URL.

        Returns:
            RawValue: The source URL, unchanged.

        Raises:
            InvalidSourceUrlError: If it is not an http or https URL.
        """
        try:
            cls.CHECK.url(value)
        except PriceCheckError as e:
            raise InvalidSourceUrlError(e.value, e.expected) from e
        return value

    @field_validator("detail", mode="before")
    def validate_detail(cls, value: RawValue) -> RawValue:
        """Validate the raw product detail: a text of at most 1000 characters (empty allowed), kept as it is.

        Args:
            value (RawValue): The raw product detail.

        Returns:
            RawValue: The product detail, unchanged.

        Raises:
            InvalidDetailError: If it is not a text of at most 1000 characters.
        """
        try:
            cls.CHECK.text(value, 1000, minimum=0, collapse=False)
        except PriceCheckError as e:
            raise InvalidDetailError(e.value, e.expected) from e
        return value

    @field_validator("product_id", mode="before")
    def validate_product_id(cls, value: RawValue) -> RawValue:
        """Validate the raw catalogue product: a whole number above 0.

        Args:
            value (RawValue): The raw catalogue product.

        Returns:
            RawValue: The checked catalogue product.

        Raises:
            InvalidProductIdError: If it is not a whole number above 0.
        """
        try:
            return cls.CHECK.whole(value, positive=True)
        except PriceCheckError as e:
            raise InvalidProductIdError(e.value, e.expected) from e
