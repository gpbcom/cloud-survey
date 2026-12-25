from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from scripts.research.regulation_paper.models.exception import InvalidUsdRateError, StudyModelError
from scripts.research.regulation_paper.models.field_check import RawValue, StudyFieldCheck


class UsdRate(BaseModel):
    """The latest exchange rate of a currency (`fx_rates`).

    Attributes:
        CHECK (ClassVar[StudyFieldCheck]): The checks of the raw fields.
        currency (str): The currency, by its ISO code.
        usd_per_unit (float): The US dollars one unit of it buys.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    CHECK: ClassVar[StudyFieldCheck] = StudyFieldCheck()

    currency: str = Field(description="The currency, by its ISO code.", examples=["EUR"])
    usd_per_unit: float = Field(gt=0, description="The US dollars one unit buys.", examples=[1.08])

    @field_validator("currency", mode="before")
    def validate_currency(cls, value: RawValue) -> Optional[str]:
        """Validate the raw currency: a text of 3 to 3 characters.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidUsdRateError: If it is not a text of 3 to 3 characters.
        """
        try:
            return cls.CHECK.text(value, "currency", 3, minimum=3)
        except StudyModelError as e:
            raise InvalidUsdRateError("currency", str(value), "a text of 3 to 3 characters") from e

    @field_validator("usd_per_unit", mode="before")
    def validate_usd_per_unit(cls, value: RawValue) -> Optional[float]:
        """Validate the raw US dollar per unit: a number above 0.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[float]: The checked value.

        Raises:
            InvalidUsdRateError: If it is not a number above 0.
        """
        try:
            return cls.CHECK.number(value, "US dollar per unit", low=0, strict_low=True)
        except StudyModelError as e:
            raise InvalidUsdRateError("usd_per_unit", str(value), "a number above 0") from e
