from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from scripts.research.regulation_paper.models.enums import CloudProvider
from scripts.research.regulation_paper.models.exception import InvalidEvidenceBarError, StudyModelError
from scripts.research.regulation_paper.models.field_check import RawValue, StudyFieldCheck


class EvidenceBar(BaseModel):
    """A bar of a check's chart (a value per provider or per use case).

    Attributes:
        CHECK (ClassVar[StudyFieldCheck]): The checks of the raw fields.
        label (str): What it measures.
        value (float): Its value, in the chart's unit.
        provider (Optional[str]): The provider it measures, coloured as `conf/providers.yaml` says.
        note (str): A short note printed after the value.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    CHECK: ClassVar[StudyFieldCheck] = StudyFieldCheck()

    label: str = Field(min_length=1, description="What it measures.", examples=["Startup web application"])
    value: float = Field(description="Its value.", examples=[0.12])
    provider: Optional[str] = Field(default=None, description="Its provider.", examples=["ibm-cloud"])
    note: str = Field(default="", description="A short note.", examples=["$2.1bn in 2019"])

    @field_validator("label", mode="before")
    def validate_label(cls, value: RawValue) -> Optional[str]:
        """Validate the raw label: a text of 1 to 200 characters.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidEvidenceBarError: If it is not a text of 1 to 200 characters.
        """
        try:
            return cls.CHECK.text(value, "label", 200)
        except StudyModelError as e:
            raise InvalidEvidenceBarError("label", str(value), "a text of 1 to 200 characters") from e

    @field_validator("value", mode="before")
    def validate_value(cls, value: RawValue) -> Optional[float]:
        """Validate the raw value: a finite a number.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[float]: The checked value.

        Raises:
            InvalidEvidenceBarError: If it is not a finite a number.
        """
        try:
            return cls.CHECK.number(value, "value")
        except StudyModelError as e:
            raise InvalidEvidenceBarError("value", str(value), "a finite a number") from e

    @field_validator("provider", mode="before")
    def validate_provider(cls, value: RawValue) -> Optional[str]:
        """Validate the raw provider: a CloudProvider value, or nothing.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidEvidenceBarError: If it is not a CloudProvider value, or nothing.
        """
        try:
            return cls.CHECK.choice(value, "provider", list(CloudProvider), optional=True)
        except StudyModelError as e:
            raise InvalidEvidenceBarError("provider", str(value), "a CloudProvider value, or nothing") from e

    @field_validator("note", mode="before")
    def validate_note(cls, value: RawValue) -> Optional[str]:
        """Validate the raw note: a text of 0 to 300 characters.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidEvidenceBarError: If it is not a text of 0 to 300 characters.
        """
        try:
            return cls.CHECK.text(value, "note", 300, minimum=0)
        except StudyModelError as e:
            raise InvalidEvidenceBarError("note", str(value), "a text of 0 to 300 characters") from e
