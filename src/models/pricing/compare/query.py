from __future__ import annotations

# Standard Library Imports.
from datetime import date
from typing import ClassVar, Dict, List, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationInfo, field_validator

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.markets.exception import MarketsModelError
from models.markets.field_check import MarketFieldCheck, RawValue
from models.pricing.enums import (
    CompareMode,
    CostPeriod,
    FinOpsLever,
    OptimisationMethod,
    PriceValueMode,
    Redundancy,
    RegionAggregate,
    ResidencyRule,
)
from models.pricing.exception import InvalidCompareQueryError


class CompareQuery(BaseModel):
    """What the providers are compared on, where the company is, and how the prices are drawn.

    Attributes:
        CHECK (ClassVar[MarketFieldCheck]): The checks of the raw fields.
        mode (CompareMode): What the providers are compared on.
        providers (List[CloudProvider]): The providers compared, every provider with prices when empty.
        country (str): The ISO code of the company's country, empty for no location (every region).
        residency (ResidencyRule): Where its data may be hosted.
        redundancy (Redundancy): How redundant the deployment is.
        overrides (Dict[CloudProvider, List[str]]): The regions a person picked per provider, replacing those of the
            location.
        aggregate (RegionAggregate): How the regions of a provider make one value.
        value_mode (PriceValueMode): How the prices are drawn.
        reference (Optional[CloudProvider]): The provider at 100 in the reference index, the first provider drawn
            when `None`.
        profile (Optional[str]): The usage profile priced (the use case of the `profile` mode).
        category (Optional[str]): The taxonomy category compared (the use case of the `category` mode).
        product_ids (List[int]): The services picked (the `equivalents` mode adds their equivalents).
        scenario (Optional[str]): The key of the growth scenario (the `growth` mode).
        method (OptimisationMethod): How the best set of services is searched (the `optimise` mode).
        alternatives (int): The ranked configurations shown after the best one (the `optimise` mode).
        levers (List[FinOpsLever]): The FinOps levers the optimiser may pull (commitments, spot, office hours,
            sustained use, negotiated discounts, own licences, ARM, storage tiering): none is the list-price
            baseline. Each one serves only the items flagged for it (interruptible, scheduled, own licences, storage
            read rarely).
        co_locate (bool): Whether every item of a configuration sits in one region (the `milp` method).
        partial (bool): Whether the items without price are left out of a workload's cost (a partial cost, said
            so) rather than leaving the provider out.
        period (CostPeriod): The period of a workload cost (US dollars per month or per year).
        founded (Optional[date]): The month the company of the growth scenario is founded, today when `None`.
    """

    CHECK: ClassVar[MarketFieldCheck] = MarketFieldCheck()

    model_config = ConfigDict(frozen=True, extra="forbid")

    mode: CompareMode = Field(default=CompareMode.PROFILE, description="What the providers are compared on.")
    providers: List[CloudProvider] = Field(default_factory=list, description="The providers compared.")
    country: str = Field(default="", description="The country of the company.")
    residency: ResidencyRule = Field(default=ResidencyRule.ANYWHERE, description="Where its data may be hosted.")
    redundancy: Redundancy = Field(default=Redundancy.SINGLE_ZONE, description="How redundant the deployment is.")
    overrides: Dict[CloudProvider, List[str]] = Field(
        default_factory=dict, description="The regions picked per provider."
    )
    aggregate: RegionAggregate = Field(
        default=RegionAggregate.MEDIAN, description="How the regions of a provider make one value."
    )
    value_mode: PriceValueMode = Field(default=PriceValueMode.ABSOLUTE, description="How the prices are drawn.")
    reference: Optional[CloudProvider] = Field(default=None, description="The provider at 100 in the reference index.")
    profile: Optional[str] = Field(default=None, description="The usage profile priced.")
    category: Optional[str] = Field(default=None, description="The taxonomy category compared.")
    product_ids: List[int] = Field(default_factory=list, description="The services picked.")
    scenario: Optional[str] = Field(default=None, description="The growth scenario.")
    founded: Optional[date] = Field(default=None, description="The month the company is founded.")
    period: CostPeriod = Field(default=CostPeriod.MONTH, description="The period of a workload cost.")
    partial: bool = Field(default=False, description="Whether the items without price are left out.")
    method: OptimisationMethod = Field(default=OptimisationMethod.MILP, description="How the best set is searched.")
    alternatives: int = Field(default=4, description="The ranked configurations after the best one.")
    levers: List[FinOpsLever] = Field(default_factory=list, description="The FinOps levers the optimiser may pull.")
    co_locate: bool = Field(default=True, description="Whether every item sits in one region.")

    @field_validator("mode", mode="before")
    def validate_mode(cls, value: RawValue) -> RawValue:
        """Validate the raw mode: a comparison mode.

        Args:
            value (RawValue): The raw mode.

        Returns:
            RawValue: The checked mode.

        Raises:
            InvalidCompareQueryError: If it is not a comparison mode.
        """
        try:
            return cls.CHECK.choice(value, "mode", [member.value for member in CompareMode])
        except MarketsModelError as e:
            raise InvalidCompareQueryError("mode", str(value), "a comparison mode") from e

    @field_validator("providers", mode="before")
    def validate_providers(cls, value: RawValue) -> RawValue:
        """Validate the raw providers: a list of cloud providers.

        Args:
            value (RawValue): The raw providers.

        Returns:
            RawValue: The checked providers.

        Raises:
            InvalidCompareQueryError: If it is not a list of cloud providers.
        """
        try:
            if value is None:
                return []
            items = cls.CHECK.items(value, "providers", "cloud providers")
            known = [provider.value for provider in CloudProvider]
            return [cls.CHECK.choice(item, "providers", known) for item in items]
        except MarketsModelError as e:
            raise InvalidCompareQueryError("providers", str(value), "a list of cloud providers") from e

    @field_validator("country", mode="before")
    def validate_country(cls, value: RawValue) -> RawValue:
        """Validate the raw country: an ISO country code or nothing.

        Args:
            value (RawValue): The raw country.

        Returns:
            RawValue: The checked country.

        Raises:
            InvalidCompareQueryError: If it is not an ISO country code or nothing.
        """
        try:
            return cls.CHECK.text(value, "country", 2, minimum=0)
        except MarketsModelError as e:
            raise InvalidCompareQueryError("country", str(value), "an ISO country code or nothing") from e

    @field_validator("residency", mode="before")
    def validate_residency(cls, value: RawValue) -> RawValue:
        """Validate the raw residency: a residency rule.

        Args:
            value (RawValue): The raw residency.

        Returns:
            RawValue: The checked residency.

        Raises:
            InvalidCompareQueryError: If it is not a residency rule.
        """
        try:
            return cls.CHECK.choice(value, "residency", [member.value for member in ResidencyRule])
        except MarketsModelError as e:
            raise InvalidCompareQueryError("residency", str(value), "a residency rule") from e

    @field_validator("redundancy", mode="before")
    def validate_redundancy(cls, value: RawValue) -> RawValue:
        """Validate the raw redundancy: a redundancy.

        Args:
            value (RawValue): The raw redundancy.

        Returns:
            RawValue: The checked redundancy.

        Raises:
            InvalidCompareQueryError: If it is not a redundancy.
        """
        try:
            return cls.CHECK.choice(value, "redundancy", [member.value for member in Redundancy])
        except MarketsModelError as e:
            raise InvalidCompareQueryError("redundancy", str(value), "a redundancy") from e

    @field_validator("overrides", mode="before")
    def validate_overrides(cls, value: RawValue) -> RawValue:
        """Validate the raw overrides: a mapping of providers to region codes.

        Args:
            value (RawValue): The raw overrides.

        Returns:
            RawValue: The checked overrides.

        Raises:
            InvalidCompareQueryError: If it is not a mapping of providers to region codes.
        """
        if value is None:
            return {}
        known = [provider.value for provider in CloudProvider]
        if not isinstance(value, dict) or any(str(key) not in known for key in value):
            raise InvalidCompareQueryError("overrides", str(value), "a mapping of providers to region codes")
        overrides: Dict[str, JsonValue] = {}
        for provider, regions in value.items():
            if not isinstance(regions, (list, tuple)):
                raise InvalidCompareQueryError(
                    "overrides", f"{provider}: {regions}", "a list of region codes per provider"
                )
            overrides[str(provider)] = [str(region).strip() for region in regions if str(region).strip()]
        return overrides

    @field_validator("aggregate", mode="before")
    def validate_aggregate(cls, value: RawValue) -> RawValue:
        """Validate the raw aggregate: a region aggregate.

        Args:
            value (RawValue): The raw aggregate.

        Returns:
            RawValue: The checked aggregate.

        Raises:
            InvalidCompareQueryError: If it is not a region aggregate.
        """
        try:
            return cls.CHECK.choice(value, "aggregate", [member.value for member in RegionAggregate])
        except MarketsModelError as e:
            raise InvalidCompareQueryError("aggregate", str(value), "a region aggregate") from e

    @field_validator("value_mode", mode="before")
    def validate_value_mode(cls, value: RawValue) -> RawValue:
        """Validate the raw value mode: a value mode.

        Args:
            value (RawValue): The raw value mode.

        Returns:
            RawValue: The checked value mode.

        Raises:
            InvalidCompareQueryError: If it is not a value mode.
        """
        try:
            return cls.CHECK.choice(value, "value_mode", [member.value for member in PriceValueMode])
        except MarketsModelError as e:
            raise InvalidCompareQueryError("value_mode", str(value), "a value mode") from e

    @field_validator("reference", mode="before")
    def validate_reference(cls, value: RawValue) -> RawValue:
        """Validate the raw reference: a cloud provider or nothing.

        Args:
            value (RawValue): The raw reference.

        Returns:
            RawValue: The checked reference.

        Raises:
            InvalidCompareQueryError: If it is not a cloud provider or nothing.
        """
        try:
            return cls.CHECK.choice(value, "reference", [member.value for member in CloudProvider], optional=True)
        except MarketsModelError as e:
            raise InvalidCompareQueryError("reference", str(value), "a cloud provider or nothing") from e

    @field_validator("profile", mode="before")
    def validate_profile(cls, value: RawValue) -> RawValue:
        """Validate the raw profile: a text of 1 to 120 characters or nothing.

        Args:
            value (RawValue): The raw profile.

        Returns:
            RawValue: The checked profile.

        Raises:
            InvalidCompareQueryError: If it is not a text of 1 to 120 characters or nothing.
        """
        try:
            return cls.CHECK.text(value, "profile", 120, optional=True)
        except MarketsModelError as e:
            raise InvalidCompareQueryError("profile", str(value), "a text of 1 to 120 characters or nothing") from e

    @field_validator("category", mode="before")
    def validate_category(cls, value: RawValue) -> RawValue:
        """Validate the raw category: a text of 1 to 200 characters or nothing.

        Args:
            value (RawValue): The raw category.

        Returns:
            RawValue: The checked category.

        Raises:
            InvalidCompareQueryError: If it is not a text of 1 to 200 characters or nothing.
        """
        try:
            return cls.CHECK.text(value, "category", 200, optional=True)
        except MarketsModelError as e:
            raise InvalidCompareQueryError("category", str(value), "a text of 1 to 200 characters or nothing") from e

    @field_validator("product_ids", mode="before")
    def validate_product_ids(cls, value: RawValue) -> RawValue:
        """Validate the raw product ids: a list of service ids.

        Args:
            value (RawValue): The raw product ids.

        Returns:
            RawValue: The checked product ids.

        Raises:
            InvalidCompareQueryError: If it is not a list of service ids.
        """
        try:
            return [] if value is None else cls.CHECK.items(value, "product_ids", "service ids")
        except MarketsModelError as e:
            raise InvalidCompareQueryError("product_ids", str(value), "a list of service ids") from e

    @field_validator("scenario", mode="before")
    def validate_scenario(cls, value: RawValue) -> RawValue:
        """Validate the raw scenario: a scenario key or nothing.

        Args:
            value (RawValue): The raw scenario.

        Returns:
            RawValue: The checked scenario.

        Raises:
            InvalidCompareQueryError: If it is not a scenario key or nothing.
        """
        try:
            return cls.CHECK.text(value, "scenario", 60, optional=True)
        except MarketsModelError as e:
            raise InvalidCompareQueryError("scenario", str(value), "a scenario key or nothing") from e

    @field_validator("founded", mode="before")
    def validate_founded(cls, value: RawValue) -> RawValue:
        """Validate the raw founded: a day or nothing.

        Args:
            value (RawValue): The raw founded.

        Returns:
            RawValue: The checked founded.

        Raises:
            InvalidCompareQueryError: If it is not a day or nothing.
        """
        try:
            return cls.CHECK.day(value, "founded", optional=True)
        except MarketsModelError as e:
            raise InvalidCompareQueryError("founded", str(value), "a day or nothing") from e

    @field_validator("period", mode="before")
    def validate_period(cls, value: RawValue) -> RawValue:
        """Validate the raw period: a cost period.

        Args:
            value (RawValue): The raw period.

        Returns:
            RawValue: The checked period.

        Raises:
            InvalidCompareQueryError: If it is not a cost period.
        """
        try:
            return cls.CHECK.choice(value, "period", [member.value for member in CostPeriod])
        except MarketsModelError as e:
            raise InvalidCompareQueryError("period", str(value), "a cost period") from e

    @field_validator("partial", mode="before")
    def validate_partial(cls, value: RawValue) -> RawValue:
        """Validate the raw partial flag: a flag.

        Args:
            value (RawValue): The raw partial flag.

        Returns:
            RawValue: The checked partial flag.

        Raises:
            InvalidCompareQueryError: If it is not a flag.
        """
        try:
            return cls.CHECK.flag(value, "partial")
        except MarketsModelError as e:
            raise InvalidCompareQueryError("partial", str(value), "a flag") from e

    @field_validator("method", mode="before")
    def validate_method(cls, value: RawValue) -> RawValue:
        """Validate the raw method: an optimisation method.

        Args:
            value (RawValue): The raw method.

        Returns:
            RawValue: The checked method.

        Raises:
            InvalidCompareQueryError: If it is not an optimisation method.
        """
        try:
            return cls.CHECK.choice(value, "method", [member.value for member in OptimisationMethod])
        except MarketsModelError as e:
            raise InvalidCompareQueryError("method", str(value), "an optimisation method") from e

    @field_validator("alternatives", mode="before")
    def validate_alternatives(cls, value: RawValue) -> RawValue:
        """Validate the raw alternatives: a whole number from 0 to 20.

        Args:
            value (RawValue): The raw alternatives.

        Returns:
            RawValue: The checked alternatives.

        Raises:
            InvalidCompareQueryError: If it is not a whole number from 0 to 20.
        """
        try:
            return cls.CHECK.number(value, "alternatives", 0, 20, integer=True)
        except MarketsModelError as e:
            raise InvalidCompareQueryError("alternatives", str(value), "a whole number from 0 to 20") from e

    @field_validator("levers", mode="before")
    def validate_levers(cls, value: RawValue) -> RawValue:
        """Validate the raw levers: a list of FinOps levers, each once.

        Args:
            value (RawValue): The raw levers.

        Returns:
            RawValue: The checked levers, in the order of `FinOpsLever`.

        Raises:
            InvalidCompareQueryError: If it is not a list of FinOps levers.
        """
        if value is None:
            return []
        known = [lever.value for lever in FinOpsLever]
        if not isinstance(value, (list, tuple)) or any(str(lever) not in known for lever in value):
            raise InvalidCompareQueryError("levers", str(value), "a list of FinOps levers")
        chosen = {str(lever) for lever in value}
        levers: List[JsonValue] = [lever for lever in known if lever in chosen]
        return levers

    @field_validator("co_locate", mode="before")
    def validate_flags(cls, value: RawValue, info: ValidationInfo) -> RawValue:
        """Validate a raw flag of the optimisation.

        Args:
            value (RawValue): The raw flag.
            info (ValidationInfo): The field validated.

        Returns:
            RawValue: The checked flag.

        Raises:
            InvalidCompareQueryError: If it is not a flag.
        """
        try:
            return cls.CHECK.flag(value, str(info.field_name))
        except MarketsModelError as e:
            raise InvalidCompareQueryError(str(info.field_name), str(value), "a flag") from e

    ############################
    # Publicly Exposed Methods #
    ############################

    def pulls(self, lever: FinOpsLever) -> bool:
        """Say whether the optimiser may pull a FinOps lever.

        Args:
            lever (FinOpsLever): The lever.

        Returns:
            bool: Whether it is asked for.
        """
        return lever in self.levers
