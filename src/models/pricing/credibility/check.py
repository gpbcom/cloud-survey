from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.markets.exception import MarketsModelError
from models.markets.field_check import MarketFieldCheck, RawValue
from models.pricing.enums import Comparability, CredibilityVerdict
from models.pricing.exception import InvalidCredibilityCheckError


class CredibilityCheck(BaseModel):
    """The simulated cost of a use case at a provider and region against a reference cost.

    Attributes:
        CHECK (ClassVar[MarketFieldCheck]): The checks of the raw fields.
        profile (str): The use case.
        provider (CloudProvider): The provider.
        region (str): The region.
        reference_usd (float): The reference cost a month.
        simulated_usd (Optional[float]): The simulated cost a month, `None` when the simulator prices none.
        deviation (Optional[float]): The simulated cost over the reference, minus 1 (0.12 is 12 % dearer), `None`
            without simulation.
        verdict (CredibilityVerdict): How close they are.
        comparability (Comparability): How close the reference is to the use case.
        note (str): What explains the gap.
    """

    CHECK: ClassVar[MarketFieldCheck] = MarketFieldCheck()

    model_config = ConfigDict(frozen=True, extra="forbid")

    profile: str = Field(description="The use case.")
    provider: CloudProvider = Field(description="The provider.")
    region: str = Field(description="The region.")
    reference_usd: float = Field(description="The reference cost a month.")
    simulated_usd: Optional[float] = Field(default=None, description="The simulated cost a month.")
    deviation: Optional[float] = Field(default=None, description="The relative deviation.")
    verdict: CredibilityVerdict = Field(description="How close they are.")
    comparability: Comparability = Field(description="How close the reference is to the use case.")
    note: str = Field(default="", description="What explains the gap.")

    @field_validator("profile", mode="before")
    def validate_profile(cls, value: RawValue) -> RawValue:
        """Validate the raw profile: a text of 1 to 120 characters.

        Args:
            value (RawValue): The raw profile.

        Returns:
            RawValue: The checked profile.

        Raises:
            InvalidCredibilityCheckError: If it is not a text of 1 to 120 characters.
        """
        try:
            return cls.CHECK.text(value, "profile", 120)
        except MarketsModelError as e:
            raise InvalidCredibilityCheckError("profile", str(value), "a text of 1 to 120 characters") from e

    @field_validator("provider", mode="before")
    def validate_provider(cls, value: RawValue) -> RawValue:
        """Validate the raw provider: a cloud provider.

        Args:
            value (RawValue): The raw provider.

        Returns:
            RawValue: The checked provider.

        Raises:
            InvalidCredibilityCheckError: If it is not a cloud provider.
        """
        try:
            return cls.CHECK.choice(value, "provider", [member.value for member in CloudProvider])
        except MarketsModelError as e:
            raise InvalidCredibilityCheckError("provider", str(value), "a cloud provider") from e

    @field_validator("region", mode="before")
    def validate_region(cls, value: RawValue) -> RawValue:
        """Validate the raw region: a text of 1 to 80 characters.

        Args:
            value (RawValue): The raw region.

        Returns:
            RawValue: The checked region.

        Raises:
            InvalidCredibilityCheckError: If it is not a text of 1 to 80 characters.
        """
        try:
            return cls.CHECK.text(value, "region", 80)
        except MarketsModelError as e:
            raise InvalidCredibilityCheckError("region", str(value), "a text of 1 to 80 characters") from e

    @field_validator("reference_usd", mode="before")
    def validate_reference_usd(cls, value: RawValue) -> RawValue:
        """Validate the raw reference usd: a number of at least 0.

        Args:
            value (RawValue): The raw reference usd.

        Returns:
            RawValue: The checked reference usd.

        Raises:
            InvalidCredibilityCheckError: If it is not a number of at least 0.
        """
        try:
            return cls.CHECK.number(value, "reference_usd", 0)
        except MarketsModelError as e:
            raise InvalidCredibilityCheckError("reference_usd", str(value), "a number of at least 0") from e

    @field_validator("simulated_usd", mode="before")
    def validate_simulated_usd(cls, value: RawValue) -> RawValue:
        """Validate the raw simulated usd: a number of at least 0 or nothing.

        Args:
            value (RawValue): The raw simulated usd.

        Returns:
            RawValue: The checked simulated usd.

        Raises:
            InvalidCredibilityCheckError: If it is not a number of at least 0 or nothing.
        """
        try:
            return cls.CHECK.number(value, "simulated_usd", 0, optional=True)
        except MarketsModelError as e:
            raise InvalidCredibilityCheckError("simulated_usd", str(value), "a number of at least 0 or nothing") from e

    @field_validator("deviation", mode="before")
    def validate_deviation(cls, value: RawValue) -> RawValue:
        """Validate the raw deviation: a number or nothing.

        Args:
            value (RawValue): The raw deviation.

        Returns:
            RawValue: The checked deviation.

        Raises:
            InvalidCredibilityCheckError: If it is not a number or nothing.
        """
        try:
            return cls.CHECK.number(value, "deviation", optional=True)
        except MarketsModelError as e:
            raise InvalidCredibilityCheckError("deviation", str(value), "a number or nothing") from e

    @field_validator("verdict", mode="before")
    def validate_verdict(cls, value: RawValue) -> RawValue:
        """Validate the raw verdict: a credibility verdict.

        Args:
            value (RawValue): The raw verdict.

        Returns:
            RawValue: The checked verdict.

        Raises:
            InvalidCredibilityCheckError: If it is not a credibility verdict.
        """
        try:
            return cls.CHECK.choice(value, "verdict", [member.value for member in CredibilityVerdict])
        except MarketsModelError as e:
            raise InvalidCredibilityCheckError("verdict", str(value), "a credibility verdict") from e

    @field_validator("comparability", mode="before")
    def validate_comparability(cls, value: RawValue) -> RawValue:
        """Validate the raw comparability: a comparability.

        Args:
            value (RawValue): The raw comparability.

        Returns:
            RawValue: The checked comparability.

        Raises:
            InvalidCredibilityCheckError: If it is not a comparability.
        """
        try:
            return cls.CHECK.choice(value, "comparability", [member.value for member in Comparability])
        except MarketsModelError as e:
            raise InvalidCredibilityCheckError("comparability", str(value), "a comparability") from e

    @field_validator("note", mode="before")
    def validate_note(cls, value: RawValue) -> RawValue:
        """Validate the raw note: a text of at most 600 characters.

        Args:
            value (RawValue): The raw note.

        Returns:
            RawValue: The checked note.

        Raises:
            InvalidCredibilityCheckError: If it is not a text of at most 600 characters.
        """
        try:
            return cls.CHECK.text(value, "note", 600, minimum=0)
        except MarketsModelError as e:
            raise InvalidCredibilityCheckError("note", str(value), "a text of at most 600 characters") from e
