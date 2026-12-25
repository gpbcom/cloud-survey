from __future__ import annotations

# Standard Library Imports.
from datetime import date
from typing import ClassVar, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from scripts.research.regulation_paper.models.exception import InvalidFreeAllowanceError, StudyModelError
from scripts.research.regulation_paper.models.field_check import RawValue, StudyFieldCheck


class FreeAllowance(BaseModel):
    """A monthly free volume a provider grants outside its price list (a free tier pooled across regions).

    Attributes:
        CHECK (ClassVar[StudyFieldCheck]): The checks of the raw fields.
        since (date): The first day it applies.
        gib (float): The free volume, in GiB a month.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    CHECK: ClassVar[StudyFieldCheck] = StudyFieldCheck()

    since: date = Field(description="The first day it applies.", examples=[date(2021, 12, 1)])
    gib: float = Field(ge=0, description="The free volume, in GiB a month.", examples=[100])

    @field_validator("since", mode="before")
    def validate_since(cls, value: RawValue) -> Optional[date]:
        """Validate the raw since: a date.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[date]: The checked value.

        Raises:
            InvalidFreeAllowanceError: If it is not a date.
        """
        try:
            return cls.CHECK.day(value, "since")
        except StudyModelError as e:
            raise InvalidFreeAllowanceError("since", str(value), "a date") from e

    @field_validator("gib", mode="before")
    def validate_gib(cls, value: RawValue) -> Optional[float]:
        """Validate the raw GiB: a number of at least 0.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[float]: The checked value.

        Raises:
            InvalidFreeAllowanceError: If it is not a number of at least 0.
        """
        try:
            return cls.CHECK.number(value, "GiB", low=0)
        except StudyModelError as e:
            raise InvalidFreeAllowanceError("gib", str(value), "a number of at least 0") from e
