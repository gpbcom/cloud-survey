from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar, List, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

# First Party Imports.
from scripts.research.regulation_paper.models.data.usage_item import UsageItem
from scripts.research.regulation_paper.models.enums import PriceUnit
from scripts.research.regulation_paper.models.exception import InvalidUsageProfileError, StudyModelError
from scripts.research.regulation_paper.models.field_check import RawValue, StudyFieldCheck


class UsageProfile(BaseModel):
    """A use case (`usage_profiles`): the items a workload uses in a month.

    Attributes:
        CHECK (ClassVar[StudyFieldCheck]): The checks of the raw fields.
        name (str): The use case.
        items (List[UsageItem]): What it uses.
    """

    model_config = ConfigDict(frozen=True, extra="ignore")

    CHECK: ClassVar[StudyFieldCheck] = StudyFieldCheck()

    name: str = Field(description="The use case.", examples=["Small web application"])
    items: List[UsageItem] = Field(description="What it uses.")

    @field_validator("name", mode="before")
    def validate_name(cls, value: RawValue) -> Optional[str]:
        """Validate the raw name: a text of 1 to 200 characters.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidUsageProfileError: If it is not a text of 1 to 200 characters.
        """
        try:
            return cls.CHECK.text(value, "name", 200)
        except StudyModelError as e:
            raise InvalidUsageProfileError("name", str(value), "a text of 1 to 200 characters") from e

    @field_validator("items", mode="before")
    def validate_items(cls, value: RawValue) -> List[JsonValue]:
        """Validate the raw items: a list of usage items.

        Args:
            value (RawValue): The raw value.

        Returns:
            List[JsonValue]: The checked value.

        Raises:
            InvalidUsageProfileError: If it is not a list of usage items.
        """
        try:
            return cls.CHECK.items(value, "items", "usage items")
        except StudyModelError as e:
            raise InvalidUsageProfileError("items", str(value), "a list of usage items") from e

    ############################
    # Publicly Exposed Methods #
    ############################

    def stored_gib(self, unit: PriceUnit) -> float:
        """Get the data the use case stores.

        Args:
            unit (PriceUnit): The unit of stored data.

        Returns:
            float: The sum of its items in that unit, in GiB.
        """
        return sum(item.quantity for item in self.items if item.unit == unit.value)
