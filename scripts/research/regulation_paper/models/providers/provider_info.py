from __future__ import annotations

# Standard Library Imports.
import re
from typing import ClassVar, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from scripts.research.regulation_paper.models.exception import InvalidProviderInfoError, StudyModelError
from scripts.research.regulation_paper.models.field_check import RawValue, StudyFieldCheck


class ProviderInfo(BaseModel):
    """How the report shows a provider.

    Attributes:
        CHECK (ClassVar[StudyFieldCheck]): The checks of the raw fields.
        COLOR_PATTERN (ClassVar[str]): A `#rrggbb` colour.
        label (str): Its short display name.
        color (str): Its chart colour, as `#rrggbb`.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    CHECK: ClassVar[StudyFieldCheck] = StudyFieldCheck()
    COLOR_PATTERN: ClassVar[str] = r"^#[0-9a-fA-F]{6}$"

    label: str = Field(description="Its short display name.", examples=["AWS"])
    color: str = Field(description="Its chart colour.", examples=["#ff9900"])

    @field_validator("label", mode="before")
    def validate_label(cls, value: RawValue) -> Optional[str]:
        """Validate the raw display name: a text of 1 to 40 characters.

        Args:
            value (RawValue): The raw display name.

        Returns:
            Optional[str]: The display name, trimmed.

        Raises:
            InvalidProviderInfoError: If it is not a text of 1 to 40 characters.
        """
        try:
            return cls.CHECK.text(value, "label", 40)
        except StudyModelError as e:
            raise InvalidProviderInfoError("label", str(value), "a text of 1 to 40 characters") from e

    @field_validator("color", mode="before")
    def validate_color(cls, value: RawValue) -> Optional[str]:
        """Validate the raw chart colour: a `#rrggbb` colour.

        Args:
            value (RawValue): The raw colour.

        Returns:
            Optional[str]: The colour.

        Raises:
            InvalidProviderInfoError: If it is not a `#rrggbb` colour.
        """
        try:
            color = cls.CHECK.text(value, "colour", 7, minimum=7)
        except StudyModelError as e:
            raise InvalidProviderInfoError("color", str(value), "a #rrggbb colour") from e
        if color is None or re.match(cls.COLOR_PATTERN, color) is None:
            raise InvalidProviderInfoError("color", str(value), "a #rrggbb colour")
        return color
