from __future__ import annotations

# Standard Library Imports.
from itertools import pairwise
from typing import ClassVar, List

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# First Party Imports.
from models.markets.exception import MarketsModelError
from models.markets.field_check import MarketFieldCheck, RawValue
from models.pricing.exception import InvalidGrowthScenarioError
from models.pricing.growth.growth_stage import GrowthStage


class GrowthScenario(BaseModel):
    """A company growing from start-up to large corporation: the usage profile of each stage of its life.

    Attributes:
        CHECK (ClassVar[MarketFieldCheck]): The checks of the raw fields.
        key (str): Its identifier.
        title (str): Its name.
        description (str): What it stands for.
        horizon_months (int): The months drawn from the founding.
        stages (List[GrowthStage]): Its stages, by start month, the first at month 0.
    """

    CHECK: ClassVar[MarketFieldCheck] = MarketFieldCheck()

    model_config = ConfigDict(frozen=True, extra="forbid")

    key: str = Field(description="Its identifier.")
    title: str = Field(description="Its name.")
    description: str = Field(default="", description="What it stands for.")
    horizon_months: int = Field(default=96, description="The months drawn from the founding.")
    stages: List[GrowthStage] = Field(default_factory=list, description="Its stages, by start month.")

    @field_validator("key", mode="before")
    def validate_key(cls, value: RawValue) -> RawValue:
        """Validate the raw key: a text of 1 to 60 characters.

        Args:
            value (RawValue): The raw key.

        Returns:
            RawValue: The checked key.

        Raises:
            InvalidGrowthScenarioError: If it is not a text of 1 to 60 characters.
        """
        try:
            return cls.CHECK.text(value, "key", 60)
        except MarketsModelError as e:
            raise InvalidGrowthScenarioError("key", str(value), "a text of 1 to 60 characters") from e

    @field_validator("title", mode="before")
    def validate_title(cls, value: RawValue) -> RawValue:
        """Validate the raw title: a text of 1 to 120 characters.

        Args:
            value (RawValue): The raw title.

        Returns:
            RawValue: The checked title.

        Raises:
            InvalidGrowthScenarioError: If it is not a text of 1 to 120 characters.
        """
        try:
            return cls.CHECK.text(value, "title", 120)
        except MarketsModelError as e:
            raise InvalidGrowthScenarioError("title", str(value), "a text of 1 to 120 characters") from e

    @field_validator("description", mode="before")
    def validate_description(cls, value: RawValue) -> RawValue:
        """Validate the raw description: a text of at most 600 characters.

        Args:
            value (RawValue): The raw description.

        Returns:
            RawValue: The checked description.

        Raises:
            InvalidGrowthScenarioError: If it is not a text of at most 600 characters.
        """
        try:
            return cls.CHECK.text(value, "description", 600, minimum=0)
        except MarketsModelError as e:
            raise InvalidGrowthScenarioError("description", str(value), "a text of at most 600 characters") from e

    @field_validator("horizon_months", mode="before")
    def validate_horizon_months(cls, value: RawValue) -> RawValue:
        """Validate the raw horizon months: a whole number from 12 to 600.

        Args:
            value (RawValue): The raw horizon months.

        Returns:
            RawValue: The checked horizon months.

        Raises:
            InvalidGrowthScenarioError: If it is not a whole number from 12 to 600.
        """
        try:
            return cls.CHECK.number(value, "horizon_months", 12, 600, integer=True)
        except MarketsModelError as e:
            raise InvalidGrowthScenarioError("horizon_months", str(value), "a whole number from 12 to 600") from e

    @field_validator("stages", mode="before")
    def validate_stages(cls, value: RawValue) -> RawValue:
        """Validate the raw stages: a list of stages.

        Args:
            value (RawValue): The raw stages.

        Returns:
            RawValue: The checked stages.

        Raises:
            InvalidGrowthScenarioError: If it is not a list of stages.
        """
        try:
            return [] if value is None else cls.CHECK.items(value, "stages", "stages")
        except MarketsModelError as e:
            raise InvalidGrowthScenarioError("stages", str(value), "a list of stages") from e

    @model_validator(mode="after")
    def validate_timeline(self) -> GrowthScenario:
        """Validate the stages: at least one, the first at month 0, then each later than the one before.

        Returns:
            GrowthScenario: The scenario.

        Raises:
            InvalidGrowthScenarioError: If there is no stage, the first is not at month 0, or two are out of order.
        """
        starts = [stage.start_month for stage in self.stages]
        if not starts or starts[0] != 0 or any(later <= earlier for earlier, later in pairwise(starts)):
            raise InvalidGrowthScenarioError("stages", str(starts), "stages from month 0, each later than the last")
        return self
