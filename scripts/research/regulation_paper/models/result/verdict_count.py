from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from scripts.research.regulation_paper.models.enums import Verdict
from scripts.research.regulation_paper.models.exception import InvalidVerdictCountError, StudyModelError
from scripts.research.regulation_paper.models.field_check import RawValue, StudyFieldCheck


class VerdictCount(BaseModel):
    """How many claims received a verdict.

    Attributes:
        CHECK (ClassVar[StudyFieldCheck]): The checks of the raw fields.
        verdict (Verdict): The verdict.
        count (int): The claims with it.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    CHECK: ClassVar[StudyFieldCheck] = StudyFieldCheck()

    verdict: Verdict = Field(description="The verdict.", examples=[Verdict.SUPPORTED])
    count: int = Field(ge=0, description="The claims with it.", examples=[2])

    @field_validator("verdict", mode="before")
    def validate_verdict(cls, value: RawValue) -> Optional[str]:
        """Validate the raw verdict: a Verdict value.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidVerdictCountError: If it is not a Verdict value.
        """
        try:
            return cls.CHECK.choice(value, "verdict", list(Verdict))
        except StudyModelError as e:
            raise InvalidVerdictCountError("verdict", str(value), "a Verdict value") from e

    @field_validator("count", mode="before")
    def validate_count(cls, value: RawValue) -> Optional[float]:
        """Validate the raw count: a whole number of at least 0.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[float]: The checked value.

        Raises:
            InvalidVerdictCountError: If it is not a whole number of at least 0.
        """
        try:
            return cls.CHECK.number(value, "count", low=0, integer=True)
        except StudyModelError as e:
            raise InvalidVerdictCountError("count", str(value), "a whole number of at least 0") from e
