from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from models.markets.exception import MarketsModelError
from models.markets.field_check import MarketFieldCheck, RawValue
from models.pricing.exception import InvalidGrowthStageError


class GrowthStage(BaseModel):
    """A stage of a company's growth: the usage profile it runs from a month of its life.

    Attributes:
        CHECK (ClassVar[MarketFieldCheck]): The checks of the raw fields.
        profile (str): The usage profile run at that stage (Prices > Usage profiles).
        label (str): What the stage is (`Start-up`, `Scale-up`...).
        start_month (int): The month of the company's life it starts (0 the founding month).
        ramp_months (int): The months the cost takes to move from the stage before to this one (0 a step).
    """

    CHECK: ClassVar[MarketFieldCheck] = MarketFieldCheck()

    model_config = ConfigDict(frozen=True, extra="forbid")

    profile: str = Field(description="The usage profile run.")
    label: str = Field(description="What the stage is.")
    start_month: int = Field(default=0, description="The month of the company's life it starts.")
    ramp_months: int = Field(default=0, description="The months it takes over from the stage before.")

    @field_validator("profile", mode="before")
    def validate_profile(cls, value: RawValue) -> RawValue:
        """Validate the raw profile: a text of 1 to 120 characters.

        Args:
            value (RawValue): The raw profile.

        Returns:
            RawValue: The checked profile.

        Raises:
            InvalidGrowthStageError: If it is not a text of 1 to 120 characters.
        """
        try:
            return cls.CHECK.text(value, "profile", 120)
        except MarketsModelError as e:
            raise InvalidGrowthStageError("profile", str(value), "a text of 1 to 120 characters") from e

    @field_validator("label", mode="before")
    def validate_label(cls, value: RawValue) -> RawValue:
        """Validate the raw label: a text of 1 to 60 characters.

        Args:
            value (RawValue): The raw label.

        Returns:
            RawValue: The checked label.

        Raises:
            InvalidGrowthStageError: If it is not a text of 1 to 60 characters.
        """
        try:
            return cls.CHECK.text(value, "label", 60)
        except MarketsModelError as e:
            raise InvalidGrowthStageError("label", str(value), "a text of 1 to 60 characters") from e

    @field_validator("start_month", mode="before")
    def validate_start_month(cls, value: RawValue) -> RawValue:
        """Validate the raw start month: a whole number from 0 to 600.

        Args:
            value (RawValue): The raw start month.

        Returns:
            RawValue: The checked start month.

        Raises:
            InvalidGrowthStageError: If it is not a whole number from 0 to 600.
        """
        try:
            return cls.CHECK.number(value, "start_month", 0, 600, integer=True)
        except MarketsModelError as e:
            raise InvalidGrowthStageError("start_month", str(value), "a whole number from 0 to 600") from e

    @field_validator("ramp_months", mode="before")
    def validate_ramp_months(cls, value: RawValue) -> RawValue:
        """Validate the raw ramp months: a whole number from 0 to 120.

        Args:
            value (RawValue): The raw ramp months.

        Returns:
            RawValue: The checked ramp months.

        Raises:
            InvalidGrowthStageError: If it is not a whole number from 0 to 120.
        """
        try:
            return cls.CHECK.number(value, "ramp_months", 0, 120, integer=True)
        except MarketsModelError as e:
            raise InvalidGrowthStageError("ramp_months", str(value), "a whole number from 0 to 120") from e
