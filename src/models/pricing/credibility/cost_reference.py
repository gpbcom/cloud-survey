from __future__ import annotations

# Standard Library Imports.
from datetime import date
from typing import ClassVar, List, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.markets.exception import MarketsModelError
from models.markets.field_check import MarketFieldCheck, RawValue
from models.pricing.credibility.reference_item import ReferenceItem
from models.pricing.enums import Comparability, ReferenceMethod
from models.pricing.exception import InvalidCostReferenceError


class CostReference(BaseModel):
    """A reference cost of a use case at a provider and region, from a credible public source.

    Attributes:
        CHECK (ClassVar[MarketFieldCheck]): The checks of the raw fields.
        reference_key (str): Its identifier (a hash of the use case, provider, region, method and first source).
        profile (str): The use case (the usage profile's name).
        provider (CloudProvider): The provider.
        region (str): The region priced.
        monthly_usd (float): The cost a month, in US dollars.
        currency_original (str): The currency of the source.
        fx_rate_used (Optional[float]): The US dollars of a unit of that currency.
        method (ReferenceMethod): How it was obtained.
        items (List[ReferenceItem]): The items priced.
        source_urls (List[str]): Where it comes from.
        retrieved (date): When it was read.
        comparability (Comparability): How close it is to the use case.
        notes (str): What it assumes.
    """

    CHECK: ClassVar[MarketFieldCheck] = MarketFieldCheck()

    model_config = ConfigDict(frozen=True, extra="forbid")

    reference_key: str = Field(description="Its identifier.")
    profile: str = Field(description="The use case.")
    provider: CloudProvider = Field(description="The provider.")
    region: str = Field(description="The region priced.")
    monthly_usd: float = Field(description="The cost a month.")
    currency_original: str = Field(default="USD", description="The currency of the source.")
    fx_rate_used: Optional[float] = Field(default=None, description="The US dollars of a unit of that currency.")
    method: ReferenceMethod = Field(description="How it was obtained.")
    items: List[ReferenceItem] = Field(default_factory=list, description="The items priced.")
    source_urls: List[str] = Field(default_factory=list, description="Where it comes from.")
    retrieved: date = Field(description="When it was read.")
    comparability: Comparability = Field(description="How close it is to the use case.")
    notes: str = Field(default="", description="What it assumes.")

    @field_validator("reference_key", mode="before")
    def validate_reference_key(cls, value: RawValue) -> RawValue:
        """Validate the raw reference key: a text of 1 to 64 characters.

        Args:
            value (RawValue): The raw reference key.

        Returns:
            RawValue: The checked reference key.

        Raises:
            InvalidCostReferenceError: If it is not a text of 1 to 64 characters.
        """
        try:
            return cls.CHECK.text(value, "reference_key", 64)
        except MarketsModelError as e:
            raise InvalidCostReferenceError("reference_key", str(value), "a text of 1 to 64 characters") from e

    @field_validator("profile", mode="before")
    def validate_profile(cls, value: RawValue) -> RawValue:
        """Validate the raw profile: a text of 1 to 120 characters.

        Args:
            value (RawValue): The raw profile.

        Returns:
            RawValue: The checked profile.

        Raises:
            InvalidCostReferenceError: If it is not a text of 1 to 120 characters.
        """
        try:
            return cls.CHECK.text(value, "profile", 120)
        except MarketsModelError as e:
            raise InvalidCostReferenceError("profile", str(value), "a text of 1 to 120 characters") from e

    @field_validator("provider", mode="before")
    def validate_provider(cls, value: RawValue) -> RawValue:
        """Validate the raw provider: a cloud provider.

        Args:
            value (RawValue): The raw provider.

        Returns:
            RawValue: The checked provider.

        Raises:
            InvalidCostReferenceError: If it is not a cloud provider.
        """
        try:
            return cls.CHECK.choice(value, "provider", [member.value for member in CloudProvider])
        except MarketsModelError as e:
            raise InvalidCostReferenceError("provider", str(value), "a cloud provider") from e

    @field_validator("region", mode="before")
    def validate_region(cls, value: RawValue) -> RawValue:
        """Validate the raw region: a text of 1 to 80 characters.

        Args:
            value (RawValue): The raw region.

        Returns:
            RawValue: The checked region.

        Raises:
            InvalidCostReferenceError: If it is not a text of 1 to 80 characters.
        """
        try:
            return cls.CHECK.text(value, "region", 80)
        except MarketsModelError as e:
            raise InvalidCostReferenceError("region", str(value), "a text of 1 to 80 characters") from e

    @field_validator("monthly_usd", mode="before")
    def validate_monthly_usd(cls, value: RawValue) -> RawValue:
        """Validate the raw monthly usd: a number of at least 0.

        Args:
            value (RawValue): The raw monthly usd.

        Returns:
            RawValue: The checked monthly usd.

        Raises:
            InvalidCostReferenceError: If it is not a number of at least 0.
        """
        try:
            return cls.CHECK.number(value, "monthly_usd", 0)
        except MarketsModelError as e:
            raise InvalidCostReferenceError("monthly_usd", str(value), "a number of at least 0") from e

    @field_validator("currency_original", mode="before")
    def validate_currency_original(cls, value: RawValue) -> RawValue:
        """Validate the raw currency original: a currency code.

        Args:
            value (RawValue): The raw currency original.

        Returns:
            RawValue: The checked currency original.

        Raises:
            InvalidCostReferenceError: If it is not a currency code.
        """
        try:
            return cls.CHECK.text(value, "currency_original", 3)
        except MarketsModelError as e:
            raise InvalidCostReferenceError("currency_original", str(value), "a currency code") from e

    @field_validator("fx_rate_used", mode="before")
    def validate_fx_rate_used(cls, value: RawValue) -> RawValue:
        """Validate the raw fx rate used: a positive rate or nothing.

        Args:
            value (RawValue): The raw fx rate used.

        Returns:
            RawValue: The checked fx rate used.

        Raises:
            InvalidCostReferenceError: If it is not a positive rate or nothing.
        """
        try:
            return cls.CHECK.number(value, "fx_rate_used", 0, strict_low=True, optional=True)
        except MarketsModelError as e:
            raise InvalidCostReferenceError("fx_rate_used", str(value), "a positive rate or nothing") from e

    @field_validator("method", mode="before")
    def validate_method(cls, value: RawValue) -> RawValue:
        """Validate the raw method: a reference method.

        Args:
            value (RawValue): The raw method.

        Returns:
            RawValue: The checked method.

        Raises:
            InvalidCostReferenceError: If it is not a reference method.
        """
        try:
            return cls.CHECK.choice(value, "method", [member.value for member in ReferenceMethod])
        except MarketsModelError as e:
            raise InvalidCostReferenceError("method", str(value), "a reference method") from e

    @field_validator("items", mode="before")
    def validate_items(cls, value: RawValue) -> RawValue:
        """Validate the raw items: a list of items.

        Args:
            value (RawValue): The raw items.

        Returns:
            RawValue: The checked items.

        Raises:
            InvalidCostReferenceError: If it is not a list of items.
        """
        try:
            return [] if value is None else cls.CHECK.items(value, "items", "items")
        except MarketsModelError as e:
            raise InvalidCostReferenceError("items", str(value), "a list of items") from e

    @field_validator("source_urls", mode="before")
    def validate_source_urls(cls, value: RawValue) -> RawValue:
        """Validate the raw source urls: a list of URLs.

        Args:
            value (RawValue): The raw source urls.

        Returns:
            RawValue: The checked source urls.

        Raises:
            InvalidCostReferenceError: If it is not a list of URLs.
        """
        try:
            return [] if value is None else cls.CHECK.items(value, "source_urls", "URLs")
        except MarketsModelError as e:
            raise InvalidCostReferenceError("source_urls", str(value), "a list of URLs") from e

    @field_validator("retrieved", mode="before")
    def validate_retrieved(cls, value: RawValue) -> RawValue:
        """Validate the raw retrieved: a day.

        Args:
            value (RawValue): The raw retrieved.

        Returns:
            RawValue: The checked retrieved.

        Raises:
            InvalidCostReferenceError: If it is not a day.
        """
        try:
            return cls.CHECK.day(value, "retrieved")
        except MarketsModelError as e:
            raise InvalidCostReferenceError("retrieved", str(value), "a day") from e

    @field_validator("comparability", mode="before")
    def validate_comparability(cls, value: RawValue) -> RawValue:
        """Validate the raw comparability: a comparability.

        Args:
            value (RawValue): The raw comparability.

        Returns:
            RawValue: The checked comparability.

        Raises:
            InvalidCostReferenceError: If it is not a comparability.
        """
        try:
            return cls.CHECK.choice(value, "comparability", [member.value for member in Comparability])
        except MarketsModelError as e:
            raise InvalidCostReferenceError("comparability", str(value), "a comparability") from e

    @field_validator("notes", mode="before")
    def validate_notes(cls, value: RawValue) -> RawValue:
        """Validate the raw notes: a text of at most 4000 characters.

        Args:
            value (RawValue): The raw notes.

        Returns:
            RawValue: The checked notes.

        Raises:
            InvalidCostReferenceError: If it is not a text of at most 4000 characters.
        """
        try:
            return cls.CHECK.text(value, "notes", 4000, minimum=0)
        except MarketsModelError as e:
            raise InvalidCostReferenceError("notes", str(value), "a text of at most 4000 characters") from e
