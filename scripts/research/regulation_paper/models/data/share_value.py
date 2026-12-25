from __future__ import annotations

# Standard Library Imports.
from datetime import date
from typing import ClassVar, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from scripts.research.regulation_paper.models.enums import Granularity
from scripts.research.regulation_paper.models.exception import InvalidShareValueError, StudyModelError
from scripts.research.regulation_paper.models.field_check import RawValue, StudyFieldCheck


class ShareValue(BaseModel):
    """One market share (`market_shares`).

    Attributes:
        CHECK (ClassVar[StudyFieldCheck]): The checks of the raw fields.
        period (date): The period measured.
        label (str): Who holds the share, e.g. `big-three`.
        granularity (Granularity): Whether the period is a quarter or a year.
        value (float): The share, in percent.
        estimate (bool): Whether the value is estimated, not published.
    """

    model_config = ConfigDict(frozen=True, extra="ignore")

    CHECK: ClassVar[StudyFieldCheck] = StudyFieldCheck()

    period: date = Field(description="The period measured.", examples=[date(2024, 1, 1)])
    label: str = Field(description="Who holds the share.", examples=["big-three"])
    granularity: Granularity = Field(description="Quarter or year.", examples=[Granularity.QUARTER])
    value: float = Field(description="The share, in percent.", examples=[70.0])
    estimate: bool = Field(default=False, description="Whether it is estimated.")

    @field_validator("period", mode="before")
    def validate_period(cls, value: RawValue) -> Optional[date]:
        """Validate the raw period: a date.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[date]: The checked value.

        Raises:
            InvalidShareValueError: If it is not a date.
        """
        try:
            return cls.CHECK.day(value, "period")
        except StudyModelError as e:
            raise InvalidShareValueError("period", str(value), "a date") from e

    @field_validator("label", mode="before")
    def validate_label(cls, value: RawValue) -> Optional[str]:
        """Validate the raw label: a text of 1 to 80 characters.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidShareValueError: If it is not a text of 1 to 80 characters.
        """
        try:
            return cls.CHECK.text(value, "label", 80)
        except StudyModelError as e:
            raise InvalidShareValueError("label", str(value), "a text of 1 to 80 characters") from e

    @field_validator("granularity", mode="before")
    def validate_granularity(cls, value: RawValue) -> Optional[str]:
        """Validate the raw granularity: a Granularity value.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidShareValueError: If it is not a Granularity value.
        """
        try:
            return cls.CHECK.choice(value, "granularity", list(Granularity))
        except StudyModelError as e:
            raise InvalidShareValueError("granularity", str(value), "a Granularity value") from e

    @field_validator("value", mode="before")
    def validate_value(cls, value: RawValue) -> Optional[float]:
        """Validate the raw value: a finite a number.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[float]: The checked value.

        Raises:
            InvalidShareValueError: If it is not a finite a number.
        """
        try:
            return cls.CHECK.number(value, "value")
        except StudyModelError as e:
            raise InvalidShareValueError("value", str(value), "a finite a number") from e

    @field_validator("estimate", mode="before")
    def validate_estimate(cls, value: RawValue) -> bool:
        """Validate the raw estimate: a boolean.

        Args:
            value (RawValue): The raw value.

        Returns:
            bool: The checked value.

        Raises:
            InvalidShareValueError: If it is not a boolean.
        """
        try:
            return cls.CHECK.flag(value, "estimate")
        except StudyModelError as e:
            raise InvalidShareValueError("estimate", str(value), "a boolean") from e
