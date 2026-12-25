from __future__ import annotations

# Standard Library Imports.
from datetime import date
from typing import ClassVar, List, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

# First Party Imports.
from scripts.research.regulation_paper.models.costs.profile_cost import ProfileCost
from scripts.research.regulation_paper.models.exception import InvalidProfileCostSetError, StudyModelError
from scripts.research.regulation_paper.models.field_check import RawValue, StudyFieldCheck


class ProfileCostSet(BaseModel):
    """The cost of every use case at every provider priced, on a day.

    Attributes:
        CHECK (ClassVar[StudyFieldCheck]): The checks of the raw fields.
        day (date): The day the use cases were priced.
        profiles (int): The use cases priced.
        costs (List[ProfileCost]): The cost of each use case at each provider pricing all its items.
        unpriced (List[str]): The concepts left out of every bill: priced nowhere, or optional and not priced
            everywhere.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    CHECK: ClassVar[StudyFieldCheck] = StudyFieldCheck()

    day: date = Field(description="The day the use cases were priced.", examples=[date(2026, 12, 22)])
    profiles: int = Field(ge=0, description="The use cases priced.", examples=[29])
    costs: List[ProfileCost] = Field(default_factory=list, description="The cost of each use case and provider.")
    unpriced: List[str] = Field(
        default_factory=list,
        description="The concepts left out of every bill: priced nowhere, or optional and not priced everywhere.",
        examples=[["Persistent block volumes"]],
    )

    @field_validator("day", mode="before")
    def validate_day(cls, value: RawValue) -> Optional[date]:
        """Validate the raw day: a date.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[date]: The checked value.

        Raises:
            InvalidProfileCostSetError: If it is not a date.
        """
        try:
            return cls.CHECK.day(value, "day")
        except StudyModelError as e:
            raise InvalidProfileCostSetError("day", str(value), "a date") from e

    @field_validator("profiles", mode="before")
    def validate_profiles(cls, value: RawValue) -> Optional[float]:
        """Validate the raw profiles: a whole number of at least 0.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[float]: The checked value.

        Raises:
            InvalidProfileCostSetError: If it is not a whole number of at least 0.
        """
        try:
            return cls.CHECK.number(value, "profiles", low=0, integer=True)
        except StudyModelError as e:
            raise InvalidProfileCostSetError("profiles", str(value), "a whole number of at least 0") from e

    @field_validator("costs", mode="before")
    def validate_costs(cls, value: RawValue) -> List[JsonValue]:
        """Validate the raw costs: a list of use case costs.

        Args:
            value (RawValue): The raw value.

        Returns:
            List[JsonValue]: The checked value.

        Raises:
            InvalidProfileCostSetError: If it is not a list of use case costs.
        """
        try:
            return cls.CHECK.items(value, "costs", "use case costs")
        except StudyModelError as e:
            raise InvalidProfileCostSetError("costs", str(value), "a list of use case costs") from e

    @field_validator("unpriced", mode="before")
    def validate_unpriced(cls, value: RawValue) -> List[str]:
        """Validate the raw unpriced: a list of texts of 1 to 200 characters.

        Args:
            value (RawValue): The raw value.

        Returns:
            List[str]: The checked value.

        Raises:
            InvalidProfileCostSetError: If it is not a list of texts of 1 to 200 characters.
        """
        try:
            return cls.CHECK.texts(value, "unpriced", 200)
        except StudyModelError as e:
            raise InvalidProfileCostSetError("unpriced", str(value), "a list of texts of 1 to 200 characters") from e
