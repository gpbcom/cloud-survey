from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from scripts.research.regulation_paper.models.enums import CloudProvider
from scripts.research.regulation_paper.models.exception import InvalidItemPriceError, StudyModelError
from scripts.research.regulation_paper.models.field_check import RawValue, StudyFieldCheck


class ItemPrice(BaseModel):
    """The cheapest current unit price of a use-case item at a provider.

    Attributes:
        CHECK (ClassVar[StudyFieldCheck]): The checks of the raw fields.
        item (int): The item's position in the items read.
        provider (str): The provider, by its identifier in the database.
        usd_per_unit (float): The price, in US dollars per unit of the item.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    CHECK: ClassVar[StudyFieldCheck] = StudyFieldCheck()

    item: int = Field(ge=0, description="The item's position in the items read.", examples=[3])
    provider: str = Field(description="The provider.", examples=["amazon-web-services"])
    usd_per_unit: float = Field(gt=0, description="The price, in US dollars per unit.", examples=[0.0416])

    @field_validator("item", mode="before")
    def validate_item(cls, value: RawValue) -> Optional[float]:
        """Validate the raw item: a whole number of at least 0.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[float]: The checked value.

        Raises:
            InvalidItemPriceError: If it is not a whole number of at least 0.
        """
        try:
            return cls.CHECK.number(value, "item", low=0, integer=True)
        except StudyModelError as e:
            raise InvalidItemPriceError("item", str(value), "a whole number of at least 0") from e

    @field_validator("provider", mode="before")
    def validate_provider(cls, value: RawValue) -> Optional[str]:
        """Validate the raw provider: a CloudProvider value.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidItemPriceError: If it is not a CloudProvider value.
        """
        try:
            return cls.CHECK.choice(value, "provider", list(CloudProvider))
        except StudyModelError as e:
            raise InvalidItemPriceError("provider", str(value), "a CloudProvider value") from e

    @field_validator("usd_per_unit", mode="before")
    def validate_usd_per_unit(cls, value: RawValue) -> Optional[float]:
        """Validate the raw US dollar per unit: a number above 0.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[float]: The checked value.

        Raises:
            InvalidItemPriceError: If it is not a number above 0.
        """
        try:
            return cls.CHECK.number(value, "US dollar per unit", low=0, strict_low=True)
        except StudyModelError as e:
            raise InvalidItemPriceError("usd_per_unit", str(value), "a number above 0") from e
