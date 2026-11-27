from __future__ import annotations

# Standard Library Imports.
import re
from typing import ClassVar, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.markets.exception import MarketsModelError
from models.markets.field_check import MarketFieldCheck, RawValue
from models.pricing.exception import InvalidBillingRuleError


class BillingRule(BaseModel):
    """How a provider bills the time of a kind of service: the increment a run is rounded up to, and the least billed.

    Attributes:
        CHECK (ClassVar[MarketFieldCheck]): The checks of the raw fields.
        provider (Optional[CloudProvider]): The provider billing, `None` for every provider (a fallback rule).
        pattern (Optional[str]): The items it applies to: a regular expression matched without case in the item's
            concept, family, operating system and label, `None` for every item of the provider.
        increment_s (int): The increment a run is rounded up to, in seconds (1 per second, 60 per minute, 3600 per
            hour).
        minimum_s (int): The least time billed per run, in seconds (60 for a one-minute minimum).
        note (str): Where the rule comes from.
    """

    CHECK: ClassVar[MarketFieldCheck] = MarketFieldCheck()

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: Optional[CloudProvider] = Field(default=None, description="The provider billing.")
    pattern: Optional[str] = Field(default=None, description="The items it applies to.")
    increment_s: int = Field(default=1, description="The increment billed, in seconds.")
    minimum_s: int = Field(default=0, description="The least billed, in seconds.")
    note: str = Field(default="", description="Where the rule comes from.")

    @field_validator("provider", mode="before")
    def validate_provider(cls, value: RawValue) -> RawValue:
        """Validate the raw provider: a cloud provider or nothing.

        Args:
            value (RawValue): The raw provider.

        Returns:
            RawValue: The checked provider.

        Raises:
            InvalidBillingRuleError: If it is not a cloud provider or nothing.
        """
        try:
            return cls.CHECK.choice(value, "provider", [member.value for member in CloudProvider], optional=True)
        except MarketsModelError as e:
            raise InvalidBillingRuleError("provider", str(value), "a cloud provider or nothing") from e

    @field_validator("pattern", mode="before")
    def validate_pattern(cls, value: RawValue) -> RawValue:
        """Validate the raw pattern: a regular expression of 1 to 200 characters or nothing.

        Args:
            value (RawValue): The raw pattern.

        Returns:
            RawValue: The checked pattern.

        Raises:
            InvalidBillingRuleError: If it is not a regular expression of 1 to 200 characters or nothing.
        """
        try:
            pattern = cls.CHECK.text(value, "pattern", 200, optional=True, collapse=False)
            re.compile(pattern or "")
            return pattern
        except (MarketsModelError, re.error) as e:
            raise InvalidBillingRuleError(
                "pattern", str(value), "a regular expression of 1 to 200 characters or nothing"
            ) from e

    @field_validator("increment_s", mode="before")
    def validate_increment_s(cls, value: RawValue) -> RawValue:
        """Validate the raw increment s: a whole number of seconds from 1 to 86400.

        Args:
            value (RawValue): The raw increment s.

        Returns:
            RawValue: The checked increment s.

        Raises:
            InvalidBillingRuleError: If it is not a whole number of seconds from 1 to 86400.
        """
        try:
            return cls.CHECK.number(value, "increment_s", 1, 86400, integer=True)
        except MarketsModelError as e:
            raise InvalidBillingRuleError("increment_s", str(value), "a whole number of seconds from 1 to 86400") from e

    @field_validator("minimum_s", mode="before")
    def validate_minimum_s(cls, value: RawValue) -> RawValue:
        """Validate the raw minimum s: a whole number of seconds from 0 to 86400.

        Args:
            value (RawValue): The raw minimum s.

        Returns:
            RawValue: The checked minimum s.

        Raises:
            InvalidBillingRuleError: If it is not a whole number of seconds from 0 to 86400.
        """
        try:
            return cls.CHECK.number(value, "minimum_s", 0, 86400, integer=True)
        except MarketsModelError as e:
            raise InvalidBillingRuleError("minimum_s", str(value), "a whole number of seconds from 0 to 86400") from e

    @field_validator("note", mode="before")
    def validate_note(cls, value: RawValue) -> RawValue:
        """Validate the raw note: a text of at most 300 characters.

        Args:
            value (RawValue): The raw note.

        Returns:
            RawValue: The checked note.

        Raises:
            InvalidBillingRuleError: If it is not a text of at most 300 characters.
        """
        try:
            return cls.CHECK.text(value, "note", 300, minimum=0)
        except MarketsModelError as e:
            raise InvalidBillingRuleError("note", str(value), "a text of at most 300 characters") from e

    ############################
    # Publicly Exposed Methods #
    ############################

    def matches(self, provider: CloudProvider, text: str) -> bool:
        """Say whether the rule applies to an item at a provider.

        Args:
            provider (CloudProvider): The provider.
            text (str): The item's concept, family, operating system and label, joined.

        Returns:
            bool: Whether it applies.
        """
        if self.provider is not None and self.provider != provider:
            return False
        return self.pattern is None or re.search(self.pattern, text, re.IGNORECASE) is not None

    def billed_seconds(self, seconds: float) -> float:
        """Get the time billed for a run.

        Args:
            seconds (float): The length of the run, in seconds.

        Returns:
            float: The time billed: rounded up to the increment, at least the minimum.
        """
        increments = -(-round(max(seconds, 0.0), 6) // self.increment_s)
        return max(float(self.minimum_s), increments * self.increment_s)
