from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.markets.exception import MarketsModelError
from models.markets.field_check import MarketFieldCheck, RawValue
from models.pricing.exception import InvalidProviderDiscountError


class ProviderDiscount(BaseModel):
    """A discount negotiated with a provider (an enterprise agreement, a private price), applied to its list prices.

    Attributes:
        CHECK (ClassVar[MarketFieldCheck]): The checks of the raw fields.
        provider (CloudProvider): The provider.
        percent (float): The discount, in percent of the list price (0 to 90).
        enabled (bool): Whether it is applied (off by default: such discounts are not public).
        note (str): Where it comes from (the agreement, its date), for people.

    Notes:
        - Such discounts are not public: the results
          flag every cost they lower as "negotiated, not public".
        - It applies to every price of the provider but the
          free ones, after the other levers.
    """

    CHECK: ClassVar[MarketFieldCheck] = MarketFieldCheck()

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: CloudProvider = Field(description="The provider.")
    percent: float = Field(default=0.0, description="The discount, in percent of the list price.")
    enabled: bool = Field(default=False, description="Whether it is applied.")
    note: str = Field(default="", description="Where it comes from.")

    @field_validator("provider", mode="before")
    def validate_provider(cls, value: RawValue) -> RawValue:
        """Validate the raw provider: a known provider.

        Args:
            value (RawValue): The raw provider.

        Returns:
            RawValue: The checked provider.

        Raises:
            InvalidProviderDiscountError: If it is not a known provider.
        """
        try:
            return cls.CHECK.choice(value, "discount provider", [provider.value for provider in CloudProvider])
        except MarketsModelError as e:
            raise InvalidProviderDiscountError("provider", str(value), "a known provider") from e

    @field_validator("percent", mode="before")
    def validate_percent(cls, value: RawValue) -> RawValue:
        """Validate the raw percent: a number from 0 to 90.

        Args:
            value (RawValue): The raw percent.

        Returns:
            RawValue: The checked percent.

        Raises:
            InvalidProviderDiscountError: If it is not a number from 0 to 90.
        """
        try:
            return cls.CHECK.number(value, "discount percent", low=0, high=90)
        except MarketsModelError as e:
            raise InvalidProviderDiscountError("percent", str(value), "a number from 0 to 90") from e

    @field_validator("enabled", mode="before")
    def validate_enabled(cls, value: RawValue) -> RawValue:
        """Validate the raw enabled flag: a flag.

        Args:
            value (RawValue): The raw enabled flag.

        Returns:
            RawValue: The checked flag.

        Raises:
            InvalidProviderDiscountError: If it is not a flag.
        """
        try:
            return cls.CHECK.flag(value, "discount enabled")
        except MarketsModelError as e:
            raise InvalidProviderDiscountError("enabled", str(value), "a flag") from e

    @field_validator("note", mode="before")
    def validate_note(cls, value: RawValue) -> RawValue:
        """Validate the raw note: a text of at most 300 characters.

        Args:
            value (RawValue): The raw note.

        Returns:
            RawValue: The checked note.

        Raises:
            InvalidProviderDiscountError: If it is not a text of at most 300 characters.
        """
        try:
            return cls.CHECK.text(value, "discount note", 300, optional=True) or ""
        except MarketsModelError as e:
            raise InvalidProviderDiscountError("note", str(value), "a text of at most 300 characters") from e

    ############################
    # Publicly Exposed Methods #
    ############################

    def factor(self) -> float:
        """Get the factor multiplying the list prices.

        Returns:
            float: `1 - percent / 100` when enabled, 1 otherwise.
        """
        return 1 - self.percent / 100 if self.enabled else 1.0
