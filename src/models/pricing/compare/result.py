from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar, List, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.markets.exception import MarketsModelError
from models.markets.field_check import MarketFieldCheck, RawValue
from models.pricing.compare.line import CompareLine
from models.pricing.compare.region_choice import RegionChoice
from models.pricing.enums import PriceValueMode
from models.pricing.exception import InvalidCompareLineError
from models.pricing.finops.lever_coverage import LeverCoverage
from models.pricing.growth.line import GrowthLine
from models.pricing.optimise.configuration import Configuration


class CompareResult(BaseModel):
    """What a comparison draws: its lines, the regions chosen at each provider and what was left out.

    Attributes:
        CHECK (ClassVar[MarketFieldCheck]): The checks of the raw fields.
        lines (List[CompareLine]): The lines drawn.
        choices (List[RegionChoice]): The regions chosen at each provider.
        unit (str): What the values are (`US dollars per month`, `index, AWS = 100`).
        value_mode (PriceValueMode): How the prices are drawn.
        reference (Optional[CloudProvider]): The provider at 100 in the reference index, `None` for absolute prices.
        notes (List[str]): What was left out, and why.
        growth (List[GrowthLine]): The cost of a growth scenario at each provider (its months without cost and
            why), empty for another comparison.
        configurations (List[Configuration]): The best configuration of each provider, its ranked alternatives and
            its spread (median, 90th-percentile and dearest picks), empty outside the `optimise` mode.
        coverage (List[LeverCoverage]): What each FinOps lever did at each provider (an optimisation): used,
            available, missing data (a warning), not applicable, off.
    """

    CHECK: ClassVar[MarketFieldCheck] = MarketFieldCheck()

    model_config = ConfigDict(frozen=True, extra="forbid")

    lines: List[CompareLine] = Field(default_factory=list, description="The lines drawn.")
    choices: List[RegionChoice] = Field(default_factory=list, description="The regions chosen at each provider.")
    unit: str = Field(default="", description="What the values are.")
    value_mode: PriceValueMode = Field(default=PriceValueMode.ABSOLUTE, description="How the prices are drawn.")
    reference: Optional[CloudProvider] = Field(default=None, description="The provider at 100.")
    notes: List[str] = Field(default_factory=list, description="What was left out, and why.")
    growth: List[GrowthLine] = Field(default_factory=list, description="The growth scenario at each provider.")
    configurations: List[Configuration] = Field(default_factory=list, description="The configurations found.")
    coverage: List[LeverCoverage] = Field(default_factory=list, description="What each FinOps lever did.")

    @field_validator("lines", mode="before")
    def validate_lines(cls, value: RawValue) -> RawValue:
        """Validate the raw lines: a list of lines.

        Args:
            value (RawValue): The raw lines.

        Returns:
            RawValue: The checked lines.

        Raises:
            InvalidCompareLineError: If it is not a list of lines.
        """
        try:
            return [] if value is None else cls.CHECK.items(value, "lines", "lines")
        except MarketsModelError as e:
            raise InvalidCompareLineError("lines", str(value), "a list of lines") from e

    @field_validator("choices", mode="before")
    def validate_choices(cls, value: RawValue) -> RawValue:
        """Validate the raw choices: a list of region choices.

        Args:
            value (RawValue): The raw choices.

        Returns:
            RawValue: The checked choices.

        Raises:
            InvalidCompareLineError: If it is not a list of region choices.
        """
        try:
            return [] if value is None else cls.CHECK.items(value, "choices", "region choices")
        except MarketsModelError as e:
            raise InvalidCompareLineError("choices", str(value), "a list of region choices") from e

    @field_validator("unit", mode="before")
    def validate_unit(cls, value: RawValue) -> RawValue:
        """Validate the raw unit: a text of at most 120 characters.

        Args:
            value (RawValue): The raw unit.

        Returns:
            RawValue: The checked unit.

        Raises:
            InvalidCompareLineError: If it is not a text of at most 120 characters.
        """
        try:
            return cls.CHECK.text(value, "unit", 120, minimum=0)
        except MarketsModelError as e:
            raise InvalidCompareLineError("unit", str(value), "a text of at most 120 characters") from e

    @field_validator("value_mode", mode="before")
    def validate_value_mode(cls, value: RawValue) -> RawValue:
        """Validate the raw value mode: a value mode.

        Args:
            value (RawValue): The raw value mode.

        Returns:
            RawValue: The checked value mode.

        Raises:
            InvalidCompareLineError: If it is not a value mode.
        """
        try:
            return cls.CHECK.choice(value, "value_mode", [member.value for member in PriceValueMode])
        except MarketsModelError as e:
            raise InvalidCompareLineError("value_mode", str(value), "a value mode") from e

    @field_validator("reference", mode="before")
    def validate_reference(cls, value: RawValue) -> RawValue:
        """Validate the raw reference: a cloud provider or nothing.

        Args:
            value (RawValue): The raw reference.

        Returns:
            RawValue: The checked reference.

        Raises:
            InvalidCompareLineError: If it is not a cloud provider or nothing.
        """
        try:
            return cls.CHECK.choice(value, "reference", [member.value for member in CloudProvider], optional=True)
        except MarketsModelError as e:
            raise InvalidCompareLineError("reference", str(value), "a cloud provider or nothing") from e

    @field_validator("notes", mode="before")
    def validate_notes(cls, value: RawValue) -> RawValue:
        """Validate the raw notes: a list of texts.

        Args:
            value (RawValue): The raw notes.

        Returns:
            RawValue: The checked notes.

        Raises:
            InvalidCompareLineError: If it is not a list of texts.
        """
        try:
            return [] if value is None else cls.CHECK.items(value, "notes", "texts")
        except MarketsModelError as e:
            raise InvalidCompareLineError("notes", str(value), "a list of texts") from e

    @field_validator("growth", mode="before")
    def validate_growth(cls, value: RawValue) -> RawValue:
        """Validate the raw growth: a list of growth lines.

        Args:
            value (RawValue): The raw growth.

        Returns:
            RawValue: The checked growth.

        Raises:
            InvalidCompareLineError: If it is not a list of growth lines.
        """
        try:
            return [] if value is None else cls.CHECK.items(value, "growth", "growth lines")
        except MarketsModelError as e:
            raise InvalidCompareLineError("growth", str(value), "a list of growth lines") from e

    @field_validator("coverage", mode="before")
    def validate_coverage(cls, value: RawValue) -> RawValue:
        """Validate the raw coverage: a list of lever coverages.

        Args:
            value (RawValue): The raw coverage.

        Returns:
            RawValue: The checked coverage.

        Raises:
            InvalidCompareLineError: If it is not a list of lever coverages.
        """
        try:
            return [] if value is None else cls.CHECK.items(value, "coverage", "lever coverages")
        except MarketsModelError as e:
            raise InvalidCompareLineError("coverage", str(value), "a list of lever coverages") from e

    @field_validator("configurations", mode="before")
    def validate_configurations(cls, value: RawValue) -> RawValue:
        """Validate the raw configurations: a list of configurations.

        Args:
            value (RawValue): The raw configurations.

        Returns:
            RawValue: The checked configurations.

        Raises:
            InvalidCompareLineError: If it is not a list of configurations.
        """
        try:
            return [] if value is None else cls.CHECK.items(value, "configurations", "configurations")
        except MarketsModelError as e:
            raise InvalidCompareLineError("configurations", str(value), "a list of configurations") from e
