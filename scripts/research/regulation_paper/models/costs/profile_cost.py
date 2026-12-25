from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from scripts.research.regulation_paper.models.enums import CloudProvider
from scripts.research.regulation_paper.models.exception import InvalidProfileCostError, StudyModelError
from scripts.research.regulation_paper.models.field_check import RawValue, StudyFieldCheck


class ProfileCost(BaseModel):
    """The monthly list cost of a use case at a provider, priced by the study from the stored prices.

    Attributes:
        CHECK (ClassVar[StudyFieldCheck]): The checks of the raw fields.
        profile (str): The use case (usage profile).
        provider (str): The provider.
        monthly_usd (float): What it costs a month at its cheapest region, in US dollars.
        stored_gib (float): The data it stores (its GiB-month items), in GiB.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    CHECK: ClassVar[StudyFieldCheck] = StudyFieldCheck()

    profile: str = Field(min_length=1, description="The use case.", examples=["Startup web application"])
    provider: str = Field(description="The provider.", examples=["amazon-web-services"])
    monthly_usd: float = Field(gt=0, description="What it costs a month.", examples=[1234.5])
    stored_gib: float = Field(ge=0, description="The data it stores, in GiB.", examples=[2048.0])

    @field_validator("profile", mode="before")
    def validate_profile(cls, value: RawValue) -> Optional[str]:
        """Validate the raw profile: a text of 1 to 200 characters.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidProfileCostError: If it is not a text of 1 to 200 characters.
        """
        try:
            return cls.CHECK.text(value, "profile", 200)
        except StudyModelError as e:
            raise InvalidProfileCostError("profile", str(value), "a text of 1 to 200 characters") from e

    @field_validator("provider", mode="before")
    def validate_provider(cls, value: RawValue) -> Optional[str]:
        """Validate the raw provider: a CloudProvider value.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidProfileCostError: If it is not a CloudProvider value.
        """
        try:
            return cls.CHECK.choice(value, "provider", list(CloudProvider))
        except StudyModelError as e:
            raise InvalidProfileCostError("provider", str(value), "a CloudProvider value") from e

    @field_validator("monthly_usd", mode="before")
    def validate_monthly_usd(cls, value: RawValue) -> Optional[float]:
        """Validate the raw monthly US dollar: a number above 0.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[float]: The checked value.

        Raises:
            InvalidProfileCostError: If it is not a number above 0.
        """
        try:
            return cls.CHECK.number(value, "monthly US dollar", low=0, strict_low=True)
        except StudyModelError as e:
            raise InvalidProfileCostError("monthly_usd", str(value), "a number above 0") from e

    @field_validator("stored_gib", mode="before")
    def validate_stored_gib(cls, value: RawValue) -> Optional[float]:
        """Validate the raw stored GiB: a number of at least 0.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[float]: The checked value.

        Raises:
            InvalidProfileCostError: If it is not a number of at least 0.
        """
        try:
            return cls.CHECK.number(value, "stored GiB", low=0)
        except StudyModelError as e:
            raise InvalidProfileCostError("stored_gib", str(value), "a number of at least 0") from e
