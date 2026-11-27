from __future__ import annotations

# Standard Library Imports.
from itertools import pairwise
from typing import ClassVar, List, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# First Party Imports.
from models.markets.exception import MarketsModelError
from models.markets.field_check import MarketFieldCheck, RawValue
from models.pricing.enums import IndicatorTone
from models.pricing.exception import InvalidIndicatorDefinitionError
from models.pricing.glossary.formula_term import FormulaTerm
from models.pricing.glossary.scale_band import ScaleBand


class IndicatorDefinition(BaseModel):
    """The definition of a price indicator: its formula, how to read it, an example and its pitfalls.

    Attributes:
        CHECK (ClassVar[MarketFieldCheck]): The checks of the raw fields.
        key (str): What is defined (a `PricingColumn` or `PricingCard` value, or a comparison measure).
        title (str): Its name.
        formula (str): Its formula, written with the symbols of its terms.
        terms (List[FormulaTerm]): The terms of the formula.
        meaning (str): What it measures.
        reading (str): How to read and use it.
        scale (List[ScaleBand]): Its interpretation scale, by increasing bound, the last band without bound (none
            for an indicator that reads no better high than low).
        example (str): A worked example.
        pitfalls (str): What it does not say.
    """

    CHECK: ClassVar[MarketFieldCheck] = MarketFieldCheck()

    model_config = ConfigDict(frozen=True, extra="forbid")

    key: str = Field(description="What is defined.")
    title: str = Field(description="Its name.")
    formula: str = Field(description="Its formula.")
    terms: List[FormulaTerm] = Field(default_factory=list, description="The terms of the formula.")
    meaning: str = Field(description="What it measures.")
    reading: str = Field(description="How to read and use it.")
    scale: List[ScaleBand] = Field(default_factory=list, description="Its interpretation scale, by bound.")
    example: str = Field(default="", description="A worked example.")
    pitfalls: str = Field(default="", description="What it does not say.")

    @field_validator("key", mode="before")
    def validate_key(cls, value: RawValue) -> RawValue:
        """Validate the raw key: a text of 1 to 60 characters.

        Args:
            value (RawValue): The raw key.

        Returns:
            RawValue: The checked key.

        Raises:
            InvalidIndicatorDefinitionError: If it is not a text of 1 to 60 characters.
        """
        try:
            return cls.CHECK.text(value, "key", 60)
        except MarketsModelError as e:
            raise InvalidIndicatorDefinitionError("key", str(value), "a text of 1 to 60 characters") from e

    @field_validator("title", mode="before")
    def validate_title(cls, value: RawValue) -> RawValue:
        """Validate the raw title: a text of 1 to 80 characters.

        Args:
            value (RawValue): The raw title.

        Returns:
            RawValue: The checked title.

        Raises:
            InvalidIndicatorDefinitionError: If it is not a text of 1 to 80 characters.
        """
        try:
            return cls.CHECK.text(value, "title", 80)
        except MarketsModelError as e:
            raise InvalidIndicatorDefinitionError("title", str(value), "a text of 1 to 80 characters") from e

    @field_validator("formula", mode="before")
    def validate_formula(cls, value: RawValue) -> RawValue:
        """Validate the raw formula: a text of 1 to 300 characters.

        Args:
            value (RawValue): The raw formula.

        Returns:
            RawValue: The checked formula.

        Raises:
            InvalidIndicatorDefinitionError: If it is not a text of 1 to 300 characters.
        """
        try:
            return cls.CHECK.text(value, "formula", 300)
        except MarketsModelError as e:
            raise InvalidIndicatorDefinitionError("formula", str(value), "a text of 1 to 300 characters") from e

    @field_validator("terms", mode="before")
    def validate_terms(cls, value: RawValue) -> RawValue:
        """Validate the raw terms: a list of terms.

        Args:
            value (RawValue): The raw terms.

        Returns:
            RawValue: The checked terms.

        Raises:
            InvalidIndicatorDefinitionError: If it is not a list of terms.
        """
        try:
            return [] if value is None else cls.CHECK.items(value, "terms", "terms")
        except MarketsModelError as e:
            raise InvalidIndicatorDefinitionError("terms", str(value), "a list of terms") from e

    @field_validator("meaning", mode="before")
    def validate_meaning(cls, value: RawValue) -> RawValue:
        """Validate the raw meaning: a text of 1 to 800 characters.

        Args:
            value (RawValue): The raw meaning.

        Returns:
            RawValue: The checked meaning.

        Raises:
            InvalidIndicatorDefinitionError: If it is not a text of 1 to 800 characters.
        """
        try:
            return cls.CHECK.text(value, "meaning", 800)
        except MarketsModelError as e:
            raise InvalidIndicatorDefinitionError("meaning", str(value), "a text of 1 to 800 characters") from e

    @field_validator("reading", mode="before")
    def validate_reading(cls, value: RawValue) -> RawValue:
        """Validate the raw reading: a text of 1 to 800 characters.

        Args:
            value (RawValue): The raw reading.

        Returns:
            RawValue: The checked reading.

        Raises:
            InvalidIndicatorDefinitionError: If it is not a text of 1 to 800 characters.
        """
        try:
            return cls.CHECK.text(value, "reading", 800)
        except MarketsModelError as e:
            raise InvalidIndicatorDefinitionError("reading", str(value), "a text of 1 to 800 characters") from e

    @field_validator("scale", mode="before")
    def validate_scale(cls, value: RawValue) -> RawValue:
        """Validate the raw scale: a list of bands.

        Args:
            value (RawValue): The raw scale.

        Returns:
            RawValue: The checked scale.

        Raises:
            InvalidIndicatorDefinitionError: If it is not a list of bands.
        """
        try:
            return [] if value is None else cls.CHECK.items(value, "scale", "bands")
        except MarketsModelError as e:
            raise InvalidIndicatorDefinitionError("scale", str(value), "a list of bands") from e

    @field_validator("example", mode="before")
    def validate_example(cls, value: RawValue) -> RawValue:
        """Validate the raw example: a text of at most 600 characters.

        Args:
            value (RawValue): The raw example.

        Returns:
            RawValue: The checked example.

        Raises:
            InvalidIndicatorDefinitionError: If it is not a text of at most 600 characters.
        """
        try:
            return cls.CHECK.text(value, "example", 600, minimum=0)
        except MarketsModelError as e:
            raise InvalidIndicatorDefinitionError("example", str(value), "a text of at most 600 characters") from e

    @field_validator("pitfalls", mode="before")
    def validate_pitfalls(cls, value: RawValue) -> RawValue:
        """Validate the raw pitfalls: a text of at most 600 characters.

        Args:
            value (RawValue): The raw pitfalls.

        Returns:
            RawValue: The checked pitfalls.

        Raises:
            InvalidIndicatorDefinitionError: If it is not a text of at most 600 characters.
        """
        try:
            return cls.CHECK.text(value, "pitfalls", 600, minimum=0)
        except MarketsModelError as e:
            raise InvalidIndicatorDefinitionError("pitfalls", str(value), "a text of at most 600 characters") from e

    @model_validator(mode="after")
    def validate_bounds(self) -> IndicatorDefinition:
        """Validate the scale: increasing bounds, only the last band without bound.

        Returns:
            IndicatorDefinition: The definition.

        Raises:
            InvalidIndicatorDefinitionError: If a bound is missing before the last band, or the bounds do not increase.
        """
        bounds = [band.upto for band in self.scale]
        if not bounds:
            return self
        known = [bound for bound in bounds[:-1] if bound is not None]
        if len(known) != len(bounds) - 1 or any(later <= earlier for earlier, later in pairwise(known)):
            raise InvalidIndicatorDefinitionError("scale", str(bounds), "increasing bounds, the last band unbounded")
        if bounds[-1] is not None and known and bounds[-1] <= known[-1]:
            raise InvalidIndicatorDefinitionError("scale", str(bounds), "increasing bounds")
        return self

    ############################
    # Publicly Exposed Methods #
    ############################

    def band(self, value: Optional[float]) -> Optional[ScaleBand]:
        """Get the band of the scale a value falls in.

        Args:
            value (Optional[float]): The value.

        Returns:
            Optional[ScaleBand]: The band, `None` without scale or value.
        """
        if value is None or not self.scale:
            return None
        return next((band for band in self.scale if band.upto is None or value < band.upto), self.scale[-1])

    def tone(self, value: Optional[float]) -> IndicatorTone:
        """Get how a value reads.

        Args:
            value (Optional[float]): The value.

        Returns:
            IndicatorTone: The tone of its band, neutral without band.
        """
        found = self.band(value)
        return found.tone if found else IndicatorTone.NEUTRAL
