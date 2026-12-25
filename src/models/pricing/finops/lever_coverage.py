from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.markets.exception import MarketsModelError
from models.markets.field_check import MarketFieldCheck, RawValue
from models.pricing.enums import FinOpsLever, LeverStatus
from models.pricing.exception import InvalidLeverCoverageError


class LeverCoverage(BaseModel):
    """What a FinOps lever did for a use case at a provider: used, available, missing data, not applicable, off.

    Attributes:
        CHECK (ClassVar[MarketFieldCheck]): The checks of the raw fields.
        provider (CloudProvider): The provider.
        lever (FinOpsLever): The lever.
        status (LeverStatus): What it did.
        saved_usd (float): What it saved a month on the best configuration, in US dollars (0 unless used).
        detail (str): Why, for people (the items it served, the data missing).

    Notes:
        - A `missing` lever is a warning: the provider's cost may be overstated, the data to price it is not stored.
    """

    CHECK: ClassVar[MarketFieldCheck] = MarketFieldCheck()

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: CloudProvider = Field(description="The provider.")
    lever: FinOpsLever = Field(description="The lever.")
    status: LeverStatus = Field(description="What it did.")
    saved_usd: float = Field(default=0.0, description="What it saved a month.")
    detail: str = Field(default="", description="Why, for people.")

    @field_validator("provider", mode="before")
    def validate_provider(cls, value: RawValue) -> RawValue:
        """Validate the raw provider: a known provider.

        Args:
            value (RawValue): The raw provider.

        Returns:
            RawValue: The checked provider.

        Raises:
            InvalidLeverCoverageError: If it is not a known provider.
        """
        try:
            return cls.CHECK.choice(value, "coverage provider", [provider.value for provider in CloudProvider])
        except MarketsModelError as e:
            raise InvalidLeverCoverageError("provider", str(value), "a known provider") from e

    @field_validator("lever", mode="before")
    def validate_lever(cls, value: RawValue) -> RawValue:
        """Validate the raw lever: a known FinOps lever.

        Args:
            value (RawValue): The raw lever.

        Returns:
            RawValue: The checked lever.

        Raises:
            InvalidLeverCoverageError: If it is not a known FinOps lever.
        """
        try:
            return cls.CHECK.choice(value, "coverage lever", [lever.value for lever in FinOpsLever])
        except MarketsModelError as e:
            raise InvalidLeverCoverageError("lever", str(value), "a known FinOps lever") from e

    @field_validator("status", mode="before")
    def validate_status(cls, value: RawValue) -> RawValue:
        """Validate the raw status: a known lever status.

        Args:
            value (RawValue): The raw status.

        Returns:
            RawValue: The checked status.

        Raises:
            InvalidLeverCoverageError: If it is not a known lever status.
        """
        try:
            return cls.CHECK.choice(value, "coverage status", [status.value for status in LeverStatus])
        except MarketsModelError as e:
            raise InvalidLeverCoverageError("status", str(value), "a known lever status") from e

    @field_validator("saved_usd", mode="before")
    def validate_saved_usd(cls, value: RawValue) -> RawValue:
        """Validate the raw saving: a number of US dollars of at least 0.

        Args:
            value (RawValue): The raw saving.

        Returns:
            RawValue: The checked saving.

        Raises:
            InvalidLeverCoverageError: If it is not a number of at least 0.
        """
        try:
            return cls.CHECK.number(value, "coverage saving", low=0)
        except MarketsModelError as e:
            raise InvalidLeverCoverageError("saved_usd", str(value), "a number of at least 0") from e

    @field_validator("detail", mode="before")
    def validate_detail(cls, value: RawValue) -> RawValue:
        """Validate the raw detail: a text of at most 500 characters.

        Args:
            value (RawValue): The raw detail.

        Returns:
            RawValue: The checked detail.

        Raises:
            InvalidLeverCoverageError: If it is not a text of at most 500 characters.
        """
        try:
            return cls.CHECK.text(value, "coverage detail", 500, optional=True) or ""
        except MarketsModelError as e:
            raise InvalidLeverCoverageError("detail", str(value), "a text of at most 500 characters") from e
