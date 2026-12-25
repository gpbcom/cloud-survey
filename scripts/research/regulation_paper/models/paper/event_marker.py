from __future__ import annotations

# Standard Library Imports.
from datetime import date
from typing import ClassVar, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from scripts.research.regulation_paper.models.enums import PolicyEvent
from scripts.research.regulation_paper.models.exception import InvalidEventMarkerError, StudyModelError
from scripts.research.regulation_paper.models.field_check import RawValue, StudyFieldCheck


class EventMarker(BaseModel):
    """A dated price or policy event, drawn on the charts.

    Attributes:
        CHECK (ClassVar[StudyFieldCheck]): The checks of the raw fields.
        event (PolicyEvent): Which event it is.
        day (date): When it happened, or happens.
        label (str): How the charts name it.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    CHECK: ClassVar[StudyFieldCheck] = StudyFieldCheck()

    event: PolicyEvent = Field(description="Which event it is.", examples=[PolicyEvent.DATA_ACT_APPLIES])
    day: date = Field(description="When it happened.", examples=[date(2025, 9, 12)])
    label: str = Field(min_length=1, description="How the charts name it.", examples=["Data Act applies"])

    @field_validator("event", mode="before")
    def validate_event(cls, value: RawValue) -> Optional[str]:
        """Validate the raw event: a PolicyEvent value.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidEventMarkerError: If it is not a PolicyEvent value.
        """
        try:
            return cls.CHECK.choice(value, "event", list(PolicyEvent))
        except StudyModelError as e:
            raise InvalidEventMarkerError("event", str(value), "a PolicyEvent value") from e

    @field_validator("day", mode="before")
    def validate_day(cls, value: RawValue) -> Optional[date]:
        """Validate the raw day: a date.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[date]: The checked value.

        Raises:
            InvalidEventMarkerError: If it is not a date.
        """
        try:
            return cls.CHECK.day(value, "day")
        except StudyModelError as e:
            raise InvalidEventMarkerError("day", str(value), "a date") from e

    @field_validator("label", mode="before")
    def validate_label(cls, value: RawValue) -> Optional[str]:
        """Validate the raw label: a text of 1 to 80 characters.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidEventMarkerError: If it is not a text of 1 to 80 characters.
        """
        try:
            return cls.CHECK.text(value, "label", 80)
        except StudyModelError as e:
            raise InvalidEventMarkerError("label", str(value), "a text of 1 to 80 characters") from e
