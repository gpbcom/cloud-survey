from __future__ import annotations

# Standard Library Imports.
import re
from typing import ClassVar, List

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.markets.exception import MarketsModelError
from models.markets.field_check import MarketFieldCheck, RawValue
from models.pricing.exception import InvalidSustainedUseRuleError


class SustainedUseRule(BaseModel):
    """A provider's automatic discount for the machines running most of the month (Google's sustained-use discount).

    Attributes:
        CHECK (ClassVar[MarketFieldCheck]): The checks of the raw fields.
        provider (CloudProvider): The provider.
        pattern (str): A regular expression matched without case in an offer's machine type or family.
        rates (List[float]): The share of the list price billed in each equal slice of the month (four quarters:
            `[1, 0.8, 0.6, 0.4]` bills the last quarter at 40 %).
        source (str): The page publishing the rule.

    Notes:
        - The discount is computed from the published rule, not read from a price: the results flag it as
          "rule-based".
        - A machine running a share `u` of the month is billed the mean of the rates over the slices it covers:
          always on, `[1, 0.8, 0.6, 0.4]` bills 70 % (30 % off).
    """

    CHECK: ClassVar[MarketFieldCheck] = MarketFieldCheck()

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: CloudProvider = Field(description="The provider.")
    pattern: str = Field(description="The machine types or families it applies to.")
    rates: List[float] = Field(description="The share billed in each slice of the month.")
    source: str = Field(default="", description="The page publishing the rule.")

    @field_validator("provider", mode="before")
    def validate_provider(cls, value: RawValue) -> RawValue:
        """Validate the raw provider: a known provider.

        Args:
            value (RawValue): The raw provider.

        Returns:
            RawValue: The checked provider.

        Raises:
            InvalidSustainedUseRuleError: If it is not a known provider.
        """
        try:
            return cls.CHECK.choice(value, "rule provider", [provider.value for provider in CloudProvider])
        except MarketsModelError as e:
            raise InvalidSustainedUseRuleError("provider", str(value), "a known provider") from e

    @field_validator("pattern", mode="before")
    def validate_pattern(cls, value: RawValue) -> RawValue:
        """Validate the raw pattern: a regular expression of 1 to 200 characters.

        Args:
            value (RawValue): The raw pattern.

        Returns:
            RawValue: The checked pattern.

        Raises:
            InvalidSustainedUseRuleError: If it is not a valid regular expression of 1 to 200 characters.
        """
        try:
            pattern = cls.CHECK.text(value, "rule pattern", 200, collapse=False)
            re.compile(str(pattern))
        except (MarketsModelError, re.error) as e:
            raise InvalidSustainedUseRuleError("pattern", str(value), "a regular expression") from e
        return pattern

    @field_validator("rates", mode="before")
    def validate_rates(cls, value: RawValue) -> RawValue:
        """Validate the raw rates: 1 to 12 shares from 0 to 1.

        Args:
            value (RawValue): The raw rates.

        Returns:
            RawValue: The checked rates.

        Raises:
            InvalidSustainedUseRuleError: If they are not 1 to 12 shares from 0 to 1.
        """
        expected = "1 to 12 shares from 0 to 1"
        if not isinstance(value, list) or not 1 <= len(value) <= 12:
            raise InvalidSustainedUseRuleError("rates", str(value), expected)
        try:
            return [cls.CHECK.number(rate, "rule rate", low=0, high=1) for rate in value]
        except MarketsModelError as e:
            raise InvalidSustainedUseRuleError("rates", str(value), expected) from e

    @field_validator("source", mode="before")
    def validate_source(cls, value: RawValue) -> RawValue:
        """Validate the raw source: a text of at most 300 characters.

        Args:
            value (RawValue): The raw source.

        Returns:
            RawValue: The checked source.

        Raises:
            InvalidSustainedUseRuleError: If it is not a text of at most 300 characters.
        """
        try:
            return cls.CHECK.text(value, "rule source", 300, optional=True) or ""
        except MarketsModelError as e:
            raise InvalidSustainedUseRuleError("source", str(value), "a text of at most 300 characters") from e

    ############################
    # Publicly Exposed Methods #
    ############################

    def matches(self, provider: CloudProvider, offer: str) -> bool:
        """Say whether the rule applies to an offer.

        Args:
            provider (CloudProvider): The offer's provider.
            offer (str): Its machine type or family.

        Returns:
            bool: Whether it is the rule's provider and the pattern is found in the offer.
        """
        return provider == self.provider and re.search(self.pattern, offer, re.IGNORECASE) is not None

    def factor(self, share: float) -> float:
        """Get the share of the list price billed for a machine running a share of the month.

        Args:
            share (float): The share of the month it runs (0 to 1).

        Returns:
            float: The mean rate over the slices it covers (1 for a machine never running).
        """
        used = min(max(share, 0.0), 1.0)
        if used == 0:
            return 1.0
        size = 1 / len(self.rates)
        billed = sum(rate * min(max(used - index * size, 0.0), size) for index, rate in enumerate(self.rates))
        return billed / used
