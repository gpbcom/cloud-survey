from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar, Dict, List, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

# First Party Imports.
from models.markets.exception import MarketsModelError
from models.markets.field_check import MarketFieldCheck, RawValue
from models.pricing.enums import Redundancy
from models.pricing.exception import InvalidGrowthCatalogError
from models.pricing.growth.growth_scenario import GrowthScenario


class GrowthCatalog(BaseModel):
    """The growth scenarios, and how redundancy and credits are costed (`conf/prices/growth-scenarios.yaml`).

    Attributes:
        CHECK (ClassVar[MarketFieldCheck]): The checks of the raw fields.
        scenarios (List[GrowthScenario]): The scenarios offered.
        redundancy (Dict[Redundancy, float]): The factor multiplying a stage's cost for each redundancy (the
            instances doubled and the traffic between zones or regions), 1 for a single zone.
        currencies (Dict[str, float]): The US dollars of a unit of each currency of the credits (`EUR: 1.08`).
        credit_days (int): How long a credit without stated duration lasts, in days.
    """

    CHECK: ClassVar[MarketFieldCheck] = MarketFieldCheck()

    model_config = ConfigDict(frozen=True, extra="forbid")

    scenarios: List[GrowthScenario] = Field(default_factory=list, description="The scenarios offered.")
    redundancy: Dict[Redundancy, float] = Field(default_factory=dict, description="The cost factor of each redundancy.")
    currencies: Dict[str, float] = Field(default_factory=dict, description="The US dollars of a unit of each currency.")
    credit_days: int = Field(default=365, description="How long a credit without duration lasts.")

    @field_validator("scenarios", mode="before")
    def validate_scenarios(cls, value: RawValue) -> RawValue:
        """Validate the raw scenarios: a list of scenarios.

        Args:
            value (RawValue): The raw scenarios.

        Returns:
            RawValue: The checked scenarios.

        Raises:
            InvalidGrowthCatalogError: If it is not a list of scenarios.
        """
        try:
            return [] if value is None else cls.CHECK.items(value, "scenarios", "scenarios")
        except MarketsModelError as e:
            raise InvalidGrowthCatalogError("scenarios", str(value), "a list of scenarios") from e

    @field_validator("redundancy", mode="before")
    def validate_redundancy(cls, value: RawValue) -> RawValue:
        """Validate the raw redundancy: a mapping of redundancies to factors of at least 1.

        Args:
            value (RawValue): The raw redundancy.

        Returns:
            RawValue: The checked redundancy.

        Raises:
            InvalidGrowthCatalogError: If it is not a mapping of redundancies to factors of at least 1.
        """
        if value is None:
            return {}
        known = [member.value for member in Redundancy]
        if not isinstance(value, dict):
            raise InvalidGrowthCatalogError(
                "redundancy", str(value), "a mapping of redundancies to factors of at least 1"
            )
        factors: Dict[str, JsonValue] = {}
        for redundancy, factor in value.items():
            if (
                str(redundancy) not in known
                or isinstance(factor, bool)
                or not isinstance(factor, (int, float))
                or factor < 1
            ):
                raise InvalidGrowthCatalogError(
                    "redundancy", f"{redundancy}: {factor}", "a factor of at least 1 per redundancy"
                )
            factors[str(redundancy)] = float(factor)
        return factors

    @field_validator("currencies", mode="before")
    def validate_currencies(cls, value: RawValue) -> RawValue:
        """Validate the raw currencies: a mapping of currency codes to positive rates.

        Args:
            value (RawValue): The raw currencies.

        Returns:
            RawValue: The checked currencies.

        Raises:
            InvalidGrowthCatalogError: If it is not a mapping of currency codes to positive rates.
        """
        if value is None:
            return {}
        if not isinstance(value, dict):
            raise InvalidGrowthCatalogError("currencies", str(value), "a mapping of currency codes to positive rates")
        rates: Dict[str, JsonValue] = {}
        for currency, rate in value.items():
            code = str(currency).strip().upper()
            if len(code) != 3 or isinstance(rate, bool) or not isinstance(rate, (int, float)) or rate <= 0:
                raise InvalidGrowthCatalogError(
                    "currencies", f"{currency}: {rate}", "a positive rate per currency code"
                )
            rates[code] = float(rate)
        return rates

    @field_validator("credit_days", mode="before")
    def validate_credit_days(cls, value: RawValue) -> RawValue:
        """Validate the raw credit days: a whole number from 1 to 3650.

        Args:
            value (RawValue): The raw credit days.

        Returns:
            RawValue: The checked credit days.

        Raises:
            InvalidGrowthCatalogError: If it is not a whole number from 1 to 3650.
        """
        try:
            return cls.CHECK.number(value, "credit_days", 1, 3650, integer=True)
        except MarketsModelError as e:
            raise InvalidGrowthCatalogError("credit_days", str(value), "a whole number from 1 to 3650") from e

    ############################
    # Publicly Exposed Methods #
    ############################

    def scenario(self, key: str) -> Optional[GrowthScenario]:
        """Get a scenario.

        Args:
            key (str): Its key.

        Returns:
            Optional[GrowthScenario]: The scenario, `None` when there is none.
        """
        return next((scenario for scenario in self.scenarios if scenario.key == key), None)

    def factor(self, redundancy: Redundancy) -> float:
        """Get the cost factor of a redundancy.

        Args:
            redundancy (Redundancy): The redundancy.

        Returns:
            float: The factor, 1 when none is configured.
        """
        return self.redundancy.get(redundancy, 1.0)
