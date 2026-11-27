from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar

# Third Party Imports.
from pydantic import ConfigDict, Field, field_validator

# First Party Imports.
from models.cloud.enums import PriceOrigin
from models.markets.exception import MarketsModelError
from models.markets.field_check import MarketFieldCheck, RawValue
from models.pricing.assumptions.assumption_set import AssumptionSet
from models.pricing.exception import InvalidAssumptionSetError


class StoredAssumptionSet(AssumptionSet):
    """The usage assumptions as the database stores them: the set, who wrote it and whether a person changed it.

    Attributes:
        CHECK (ClassVar[MarketFieldCheck]): The checks of the raw fields.
        defaults, stages, billing: Those of `AssumptionSet`.
        name (str): The set's name (`current`, the set in force).
        origin (PriceOrigin): Who wrote it (`crawler` for the shipped set).
        edited (bool): Whether a person changed it (the shipped file then never overwrites it).
    """

    CHECK: ClassVar[MarketFieldCheck] = MarketFieldCheck()

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(default="current", description="The set's name.")
    origin: PriceOrigin = Field(default=PriceOrigin.CRAWLER, description="Who wrote it.")
    edited: bool = Field(default=False, description="Whether a person changed it.")

    @field_validator("name", mode="before")
    def validate_name(cls, value: RawValue) -> RawValue:
        """Validate the raw name: a text of 1 to 40 characters.

        Args:
            value (RawValue): The raw name.

        Returns:
            RawValue: The checked name.

        Raises:
            InvalidAssumptionSetError: If it is not a text of 1 to 40 characters.
        """
        try:
            return cls.CHECK.text(value, "name", 40)
        except MarketsModelError as e:
            raise InvalidAssumptionSetError("name", str(value), "a text of 1 to 40 characters") from e

    @field_validator("origin", mode="before")
    def validate_origin(cls, value: RawValue) -> RawValue:
        """Validate the raw origin: a price origin.

        Args:
            value (RawValue): The raw origin.

        Returns:
            RawValue: The checked origin.

        Raises:
            InvalidAssumptionSetError: If it is not a price origin.
        """
        try:
            return cls.CHECK.choice(value, "origin", [member.value for member in PriceOrigin])
        except MarketsModelError as e:
            raise InvalidAssumptionSetError("origin", str(value), "a price origin") from e

    @field_validator("edited", mode="before")
    def validate_edited(cls, value: RawValue) -> RawValue:
        """Validate the raw edited: a flag.

        Args:
            value (RawValue): The raw edited.

        Returns:
            RawValue: The checked edited.

        Raises:
            InvalidAssumptionSetError: If it is not a flag.
        """
        try:
            return cls.CHECK.flag(value, "edited")
        except MarketsModelError as e:
            raise InvalidAssumptionSetError("edited", str(value), "a flag") from e

    ############################
    # Publicly Exposed Methods #
    ############################

    def assumptions(self) -> AssumptionSet:
        """Get the set without its storage fields.

        Returns:
            AssumptionSet: The assumptions.
        """
        return AssumptionSet(defaults=self.defaults, stages=self.stages, billing=self.billing)
