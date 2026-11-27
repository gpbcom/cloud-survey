from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from models.markets.exception import MarketsModelError
from models.markets.field_check import MarketFieldCheck, RawValue
from models.pricing.enums import IndicatorTone
from models.pricing.exception import InvalidScaleBandError


class ScaleBand(BaseModel):
    """A band of an indicator's interpretation scale: the values up to a bound, and how they read.

    Attributes:
        CHECK (ClassVar[MarketFieldCheck]): The checks of the raw fields.
        upto (Optional[float]): The highest value of the band (excluded), `None` for the last band (no bound).
        tone (IndicatorTone): How the values of the band read.
        label (str): What the band means.
    """

    CHECK: ClassVar[MarketFieldCheck] = MarketFieldCheck()

    model_config = ConfigDict(frozen=True, extra="forbid")

    upto: Optional[float] = Field(default=None, description="The highest value of the band.")
    tone: IndicatorTone = Field(description="How the values of the band read.")
    label: str = Field(description="What the band means.")

    @field_validator("upto", mode="before")
    def validate_upto(cls, value: RawValue) -> RawValue:
        """Validate the raw upto: a number or nothing.

        Args:
            value (RawValue): The raw upto.

        Returns:
            RawValue: The checked upto.

        Raises:
            InvalidScaleBandError: If it is not a number or nothing.
        """
        try:
            return cls.CHECK.number(value, "upto", optional=True)
        except MarketsModelError as e:
            raise InvalidScaleBandError("upto", str(value), "a number or nothing") from e

    @field_validator("tone", mode="before")
    def validate_tone(cls, value: RawValue) -> RawValue:
        """Validate the raw tone: an indicator tone.

        Args:
            value (RawValue): The raw tone.

        Returns:
            RawValue: The checked tone.

        Raises:
            InvalidScaleBandError: If it is not an indicator tone.
        """
        try:
            return cls.CHECK.choice(value, "tone", [member.value for member in IndicatorTone])
        except MarketsModelError as e:
            raise InvalidScaleBandError("tone", str(value), "an indicator tone") from e

    @field_validator("label", mode="before")
    def validate_label(cls, value: RawValue) -> RawValue:
        """Validate the raw label: a text of 1 to 200 characters.

        Args:
            value (RawValue): The raw label.

        Returns:
            RawValue: The checked label.

        Raises:
            InvalidScaleBandError: If it is not a text of 1 to 200 characters.
        """
        try:
            return cls.CHECK.text(value, "label", 200)
        except MarketsModelError as e:
            raise InvalidScaleBandError("label", str(value), "a text of 1 to 200 characters") from e
