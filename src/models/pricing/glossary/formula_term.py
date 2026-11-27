from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from models.markets.exception import MarketsModelError
from models.markets.field_check import MarketFieldCheck, RawValue
from models.pricing.exception import InvalidFormulaTermError


class FormulaTerm(BaseModel):
    """A term of an indicator's formula, coloured alike in the formula and in its explanation.

    Attributes:
        CHECK (ClassVar[MarketFieldCheck]): The checks of the raw fields.
        symbol (str): The term as the formula writes it.
        meaning (str): What it is.
    """

    CHECK: ClassVar[MarketFieldCheck] = MarketFieldCheck()

    model_config = ConfigDict(frozen=True, extra="forbid")

    symbol: str = Field(description="The term as the formula writes it.")
    meaning: str = Field(description="What it is.")

    @field_validator("symbol", mode="before")
    def validate_symbol(cls, value: RawValue) -> RawValue:
        """Validate the raw symbol: a text of 1 to 40 characters.

        Args:
            value (RawValue): The raw symbol.

        Returns:
            RawValue: The checked symbol.

        Raises:
            InvalidFormulaTermError: If it is not a text of 1 to 40 characters.
        """
        try:
            return cls.CHECK.text(value, "symbol", 40)
        except MarketsModelError as e:
            raise InvalidFormulaTermError("symbol", str(value), "a text of 1 to 40 characters") from e

    @field_validator("meaning", mode="before")
    def validate_meaning(cls, value: RawValue) -> RawValue:
        """Validate the raw meaning: a text of 1 to 400 characters.

        Args:
            value (RawValue): The raw meaning.

        Returns:
            RawValue: The checked meaning.

        Raises:
            InvalidFormulaTermError: If it is not a text of 1 to 400 characters.
        """
        try:
            return cls.CHECK.text(value, "meaning", 400)
        except MarketsModelError as e:
            raise InvalidFormulaTermError("meaning", str(value), "a text of 1 to 400 characters") from e
