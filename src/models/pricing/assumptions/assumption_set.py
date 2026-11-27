from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar, Dict, List, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from models.cloud.enums import CloudProvider, CompanySegment
from models.cloud.prices.profiles.usage_assumptions import UsageAssumptions
from models.cloud.prices.profiles.usage_item import UsageItem
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.markets.exception import MarketsModelError
from models.markets.field_check import MarketFieldCheck, RawValue
from models.pricing.assumptions.billing_rule import BillingRule
from models.pricing.exception import InvalidAssumptionSetError


class AssumptionSet(BaseModel):
    """The usage assumptions below the profiles: the global defaults, those of each company stage, the billing rules.

    Attributes:
        CHECK (ClassVar[MarketFieldCheck]): The checks of the raw fields.
        defaults (UsageAssumptions): The global defaults.
        stages (Dict[CompanySegment, UsageAssumptions]): The assumptions of each company stage (the users, the
            scale, the uptime of a start-up...).
        billing (List[BillingRule]): The billing rules, the first matching an item at a provider wins (continuous
            billing without).

    Notes:
        - The shipped set is `conf/prices/usage-assumptions.yaml`, a person's edits are saved over it
          (`data/settings/usage-assumptions.yaml`).
        - An item's assumptions are its own over its profile's, over its stage's, over the defaults (`layered`).
    """

    CHECK: ClassVar[MarketFieldCheck] = MarketFieldCheck()

    model_config = ConfigDict(frozen=True, extra="forbid")

    defaults: UsageAssumptions = Field(default_factory=UsageAssumptions, description="The global defaults.")
    stages: Dict[CompanySegment, UsageAssumptions] = Field(
        default_factory=dict, description="The assumptions of each company stage."
    )
    billing: List[BillingRule] = Field(default_factory=list, description="The billing rules, the first matching wins.")

    @field_validator("defaults", mode="before")
    def validate_defaults(cls, value: RawValue) -> RawValue:
        """Validate the raw defaults: a mapping of assumptions.

        Args:
            value (RawValue): The raw defaults.

        Returns:
            RawValue: The checked defaults.

        Raises:
            InvalidAssumptionSetError: If it is not a mapping of assumptions.
        """
        if value is None or isinstance(value, UsageAssumptions):
            return value
        if not isinstance(value, dict):
            raise InvalidAssumptionSetError("defaults", str(value), "a mapping of assumptions")
        return value

    @field_validator("stages", mode="before")
    def validate_stages(cls, value: RawValue) -> RawValue:
        """Validate the raw stages: a mapping of company segments to assumptions.

        Args:
            value (RawValue): The raw stages.

        Returns:
            RawValue: The checked stages.

        Raises:
            InvalidAssumptionSetError: If it is not a mapping of company segments to assumptions.
        """
        if value is None:
            return {}
        known = [segment.value for segment in CompanySegment]
        if not isinstance(value, dict) or any(str(key) not in known for key in value):
            raise InvalidAssumptionSetError("stages", str(value), "a mapping of company segments to assumptions")
        return {str(key): assumptions for key, assumptions in value.items()}

    @field_validator("billing", mode="before")
    def validate_billing(cls, value: RawValue) -> RawValue:
        """Validate the raw billing: a list of billing rules.

        Args:
            value (RawValue): The raw billing.

        Returns:
            RawValue: The checked billing.

        Raises:
            InvalidAssumptionSetError: If it is not a list of billing rules.
        """
        try:
            return [] if value is None else cls.CHECK.items(value, "billing", "billing rules")
        except MarketsModelError as e:
            raise InvalidAssumptionSetError("billing", str(value), "a list of billing rules") from e

    ############################
    # Publicly Exposed Methods #
    ############################

    def layered(
        self, item: UsageItem, profile: Optional[UsageProfile] = None, segment: Optional[CompanySegment] = None
    ) -> UsageAssumptions:
        """Get the assumptions of an item: its own over its profile's, over its stage's, over the defaults.

        Args:
            item (UsageItem): The item.
            profile (Optional[UsageProfile]): Its profile, if any.
            segment (Optional[CompanySegment]): The company stage, that of the profile by default.

        Returns:
            UsageAssumptions: The assumptions layered.
        """
        stage = segment or (profile.segment if profile else None)
        layered = self.defaults
        for level in (
            self.stages.get(stage) if stage else None,
            profile.assumptions if profile else None,
            item.usage.assumptions if item.usage else None,
        ):
            if level is not None:
                layered = level.over(layered)
        return layered

    def rule(self, provider: CloudProvider, item: UsageItem) -> BillingRule:
        """Get the billing rule of an item at a provider.

        Args:
            provider (CloudProvider): The provider.
            item (UsageItem): The item.

        Returns:
            BillingRule: The first rule matching, continuous billing (per second, no minimum) without.
        """
        text = " ".join(part for part in (item.concept, item.family, item.os, item.label) if part)
        return next((rule for rule in self.billing if rule.matches(provider, text)), BillingRule())

    def rules_of(self, provider: CloudProvider) -> List[BillingRule]:
        """List the billing rules of a provider (its own, then those of every provider).

        Args:
            provider (CloudProvider): The provider.

        Returns:
            List[BillingRule]: The rules, in order.
        """
        return [rule for rule in self.billing if rule.provider in (provider, None)]
