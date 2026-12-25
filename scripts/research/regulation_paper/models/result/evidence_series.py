from __future__ import annotations

# Standard Library Imports.
from datetime import date
from typing import ClassVar, List, Optional, Tuple

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from scripts.research.regulation_paper.models.enums import CloudProvider
from scripts.research.regulation_paper.models.exception import InvalidEvidenceSeriesError, StudyModelError
from scripts.research.regulation_paper.models.field_check import RawValue, StudyFieldCheck


class EvidenceSeries(BaseModel):
    """A dated series of a check's chart.

    Attributes:
        CHECK (ClassVar[StudyFieldCheck]): The checks of the raw fields.
        label (str): Its name in the legend.
        provider (Optional[str]): The provider it measures, coloured as `conf/providers.yaml` says.
        points (List[Tuple[date, float]]): Its values, oldest first.
        dashed (bool): Whether it is drawn dashed (an estimate).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    CHECK: ClassVar[StudyFieldCheck] = StudyFieldCheck()

    label: str = Field(min_length=1, description="Its name in the legend.", examples=["Big three"])
    provider: Optional[str] = Field(default=None, description="Its provider.", examples=["amazon-web-services"])
    points: List[Tuple[date, float]] = Field(
        default_factory=list, description="Its values, oldest first.", examples=[[(date(2024, 1, 1), 70.0)]]
    )
    dashed: bool = Field(default=False, description="Whether it is drawn dashed.", examples=[False])

    @field_validator("label", mode="before")
    def validate_label(cls, value: RawValue) -> Optional[str]:
        """Validate the raw label: a text of 1 to 200 characters.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidEvidenceSeriesError: If it is not a text of 1 to 200 characters.
        """
        try:
            return cls.CHECK.text(value, "label", 200)
        except StudyModelError as e:
            raise InvalidEvidenceSeriesError("label", str(value), "a text of 1 to 200 characters") from e

    @field_validator("provider", mode="before")
    def validate_provider(cls, value: RawValue) -> Optional[str]:
        """Validate the raw provider: a CloudProvider value, or nothing.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidEvidenceSeriesError: If it is not a CloudProvider value, or nothing.
        """
        try:
            return cls.CHECK.choice(value, "provider", list(CloudProvider), optional=True)
        except StudyModelError as e:
            raise InvalidEvidenceSeriesError("provider", str(value), "a CloudProvider value, or nothing") from e

    @field_validator("points", mode="before")
    def validate_points(cls, value: RawValue) -> List[Tuple[date, float]]:
        """Validate the raw points: a list of (date, number) pairs.

        Args:
            value (RawValue): The raw value.

        Returns:
            List[Tuple[date, float]]: The checked value.

        Raises:
            InvalidEvidenceSeriesError: If it is not a list of (date, number) pairs.
        """
        try:
            return cls.CHECK.points(value, "points")
        except StudyModelError as e:
            raise InvalidEvidenceSeriesError("points", str(value), "a list of (date, number) pairs") from e

    @field_validator("dashed", mode="before")
    def validate_dashed(cls, value: RawValue) -> bool:
        """Validate the raw dashed: a boolean.

        Args:
            value (RawValue): The raw value.

        Returns:
            bool: The checked value.

        Raises:
            InvalidEvidenceSeriesError: If it is not a boolean.
        """
        try:
            return cls.CHECK.flag(value, "dashed")
        except StudyModelError as e:
            raise InvalidEvidenceSeriesError("dashed", str(value), "a boolean") from e
