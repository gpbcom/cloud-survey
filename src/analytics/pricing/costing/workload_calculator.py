from __future__ import annotations

# Standard Library Imports.
from datetime import date
from decimal import Decimal
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Sequence, Set, Tuple

# First Party Imports.
from analytics.pricing.costing.item_resolver import ItemResolver
from analytics.pricing.costing.usage_quantifier import UsageQuantifier
from models.cloud.enums import CloudProvider, CompanySegment, FreeTierKind
from models.cloud.prices.profiles.usage_item import UsageItem
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.pricing.assumptions.assumption_set import AssumptionSet
from models.pricing.enums import CostPeriod
from models.pricing.profiles.free_offer import FreeOffer
from models.pricing.profiles.item_price_series import ItemPriceSeries
from models.pricing.profiles.profile_cost import ProfileCost

type ItemBill = Tuple[UsageItem, Decimal, str]
type MonthCost = Tuple[float, float, List[Tuple[str, float]]]
type PriceTable = Dict[str, Dict[date, float]]


class WorkloadCalculator:
    """Cost a usage profile at a provider: the quantities billed under the usage assumptions, times the item prices.

    Attributes:
        MONTHS (ClassVar[Dict[CostPeriod, int]]): The months a period sums.
        GLOBAL (ClassVar[str]): The region of a price applying in every region.
        assumptions (AssumptionSet): The usage assumptions below the profiles, and the billing rules.
        quantifier (UsageQuantifier): Turns the drivers into quantities billed.
        resolver (ItemResolver): Replaces an item without equivalent service by its fallbacks, or leaves it out.
        logger (Logger): The calculator logger.

    Notes:
        - The cost of a month is the sum over the items of their quantity billed (`UsageQuantifier`) less their free
          quota, times their price of the month. A month an item has no price has no cost.
        - A year is the sum of twelve months at the prices of the month, the storage growing month by month.
        - The free quotas always applied are the always-free ones. The trials apply only from an account's opening
          (`day`), in a growth scenario. The sign-up credits are the growth scenario's (`GrowthCoster`).
        - Prices per region: an item priced `global` is priced so in every region of its provider.
        - A service without equivalent at a provider (or not launched yet in a month) is replaced by the item's
          fallbacks, or left out when optional (`ItemResolver`): the provider stays in the comparison, and
          `ProfileCost.substitutions` says what changed.
    """

    MONTHS: ClassVar[Dict[CostPeriod, int]] = {CostPeriod.MONTH: 1, CostPeriod.YEAR: 12}
    GLOBAL: ClassVar[str] = "global"

    def __init__(
        self, assumptions: AssumptionSet, quantifier: UsageQuantifier, logger: Optional[Logger] = None
    ) -> None:
        """Initialize the calculator.

        Args:
            assumptions (AssumptionSet): The usage assumptions below the profiles, and the billing rules.
            quantifier (UsageQuantifier): Turns the drivers into quantities billed.
            logger (Optional[Logger]): The calculator logger.
        """
        self.assumptions = assumptions
        self.quantifier = quantifier
        self.logger = logger if logger else getLogger(__name__)
        self.resolver = ItemResolver(self.logger)

    ############################
    # Internal Helpers Methods #
    ############################

    def _quota(self, offers: Sequence[FreeOffer], provider: CloudProvider, label: str, day: Optional[int]) -> Decimal:
        """Sum the free quotas of an item at a provider.

        Args:
            offers (Sequence[FreeOffer]): The free offers.
            provider (CloudProvider): The provider.
            label (str): The item.
            day (Optional[int]): The days since the account opened, `None` for the always-free quotas only.

        Returns:
            Decimal: The quantity free a month, in the item's unit.
        """
        free = Decimal(0)
        for offer in offers:
            if offer.provider != provider or offer.label != label or offer.kind == FreeTierKind.CREDIT:
                continue
            if offer.kind == FreeTierKind.ALWAYS_FREE or (day is not None and offer.active(day)):
                free += Decimal(str(offer.quantity))
        return free

    ############################
    # Publicly Exposed Methods #
    ############################

    def covered(self, item: UsageItem, table: PriceTable) -> Set[date]:
        """Get the months an item can be costed at a provider: priced itself, or every fallback priced, or optional.

        Args:
            item (UsageItem): The item.
            table (PriceTable): The prices of each item (and fallback, under its priced label) by month.

        Returns:
            Set[date]: The months (every month of the table for an optional item).
        """
        own = set(table.get(item.label, {}))
        labels = [f"{item.label}{ItemResolver.SEPARATOR}{fallback.label}" for fallback in item.fallbacks]
        if labels:
            own |= set.intersection(*(set(table.get(label, {})) for label in labels))
        if item.optional:
            own |= {month for values in table.values() for month in values}
        return own

    def tables(self, series: Sequence[ItemPriceSeries]) -> Dict[Tuple[CloudProvider, Optional[str]], PriceTable]:
        """Arrange the item prices by provider and region.

        Args:
            series (Sequence[ItemPriceSeries]): The monthly prices of the items.

        Returns:
            Dict[Tuple[CloudProvider, Optional[str]], PriceTable]: The prices of each item by month, for each provider
                and region (`None` for the cheapest of the regions read), a `global` price in every region unless the
                region prices the item itself, the cheapest of several prices of a region kept.
        """
        by_provider: Dict[CloudProvider, List[ItemPriceSeries]] = {}
        for line in series:
            by_provider.setdefault(line.provider, []).append(line)
        tables: Dict[Tuple[CloudProvider, Optional[str]], PriceTable] = {}
        for provider, lines in by_provider.items():
            regions: Set[str] = {line.region for line in lines if line.region != self.GLOBAL} or {self.GLOBAL}
            for region in sorted(regions):
                own: PriceTable = {}
                shared: PriceTable = {}
                for line in lines:
                    target = own if line.region == region else shared if line.region == self.GLOBAL else None
                    if target is None:
                        continue
                    values = target.setdefault(line.label, {})
                    for month, price in line.points:
                        values[month] = min(values.get(month, price), price)
                labels = set(own) | set(shared)
                tables[(provider, region or None)] = {
                    label: {**shared.get(label, {}), **own.get(label, {})} for label in labels
                }
        return tables

    def bill(
        self, profile: UsageProfile, provider: CloudProvider, month: int = 0, segment: Optional[CompanySegment] = None
    ) -> List[ItemBill]:
        """Get the quantity billed of each item of a profile at a provider in a month.

        Args:
            profile (UsageProfile): The profile.
            provider (CloudProvider): The provider (its billing rules).
            month (int): The months since the workload started.
            segment (Optional[CompanySegment]): The company stage, that of the profile by default.

        Returns:
            List[ItemBill]: Each item, its quantity billed in its unit, and a note when an assumption cannot apply.
        """
        bills: List[ItemBill] = []
        for item in profile.items:
            layered = self.assumptions.layered(item, profile, segment)
            quantity, note = self.quantifier.billed(item, layered, self.assumptions.rule(provider, item), month)
            bills.append((item, quantity, note))
        return bills

    def month_cost(
        self,
        profile: UsageProfile,
        provider: CloudProvider,
        prices: Dict[str, float],
        month: int = 0,
        segment: Optional[CompanySegment] = None,
        offers: Sequence[FreeOffer] = (),
        day: Optional[int] = None,
        partial: bool = False,
    ) -> Optional[MonthCost]:
        """Cost a profile at a provider in a month.

        Args:
            profile (UsageProfile): The profile.
            provider (CloudProvider): The provider.
            prices (Dict[str, float]): The price of each item that month, in US dollars per unit of the item.
            month (int): The months since the workload started.
            segment (Optional[CompanySegment]): The company stage, that of the profile by default.
            offers (Sequence[FreeOffer]): The free offers of the providers.
            day (Optional[int]): The days since the account opened (its trials apply), `None` for the always-free
                quotas only.
            partial (bool): Whether an item without price is left out (else the month has no cost).

        Returns:
            Optional[MonthCost]: The cost in US dollars, what the free quotas saved, and the cost of each item,
                `None` when an item has no price (when no item has one, partial).
        """
        profile, _ = self.resolver.resolve(profile, prices.keys())
        cost, saved = Decimal(0), Decimal(0)
        breakdown: List[Tuple[str, float]] = []
        for item, quantity, _ in self.bill(profile, provider, month, segment):
            price = prices.get(item.label)
            if price is None and partial:
                self.logger.debug("%s has no price at %s: left out of the partial cost.", item.label, provider.value)
                continue
            if price is None:
                self.logger.debug("%s has no price at %s this month: no cost.", item.label, provider.value)
                return None
            unit = Decimal(str(price))
            paid = max(Decimal(0), quantity - self._quota(offers, provider, item.label, day))
            cost += paid * unit
            saved += (quantity - paid) * unit
            breakdown.append((item.label, float(paid * unit)))
        return (float(cost), float(saved), breakdown) if breakdown else None

    def costs(
        self,
        profile: UsageProfile,
        series: Sequence[ItemPriceSeries],
        period: CostPeriod = CostPeriod.MONTH,
        segment: Optional[CompanySegment] = None,
        offers: Sequence[FreeOffer] = (),
        factor: float = 1.0,
        partial: bool = False,
    ) -> List[ProfileCost]:
        """Cost a profile at each provider (and region) over the months of its item prices.

        Args:
            profile (UsageProfile): The profile.
            series (Sequence[ItemPriceSeries]): The monthly prices of its items.
            period (CostPeriod): The period of a cost: a month, or a year (twelve months at the month's prices).
            segment (Optional[CompanySegment]): The company stage, that of the profile by default.
            offers (Sequence[FreeOffer]): The free offers (the always-free quotas apply).
            factor (float): The factor of the redundancy.
            partial (bool): Whether the items without price are left out (their names kept in `missing`), else a
                provider missing an item has no cost.

        Returns:
            List[ProfileCost]: The cost of each provider (and region) pricing at least one item, by provider and
                region.
        """
        costs: List[ProfileCost] = []
        if not profile.items:
            self.logger.warning("The profile %r has no item: nothing to cost.", profile.name)
            return costs
        for (provider, region), table in sorted(self.tables(series).items(), key=lambda pair: str(pair[0])):
            _, substitutions = self.resolver.resolve(profile, [label for label, values in table.items() if values])
            months = [self.covered(item, table) for item in profile.items]
            missing = [item.label for item, covered in zip(profile.items, months, strict=True) if not covered]
            shared = sorted(set.union(*months) if partial else set.intersection(*months))
            points: List[Tuple[date, float]] = []
            latest: Optional[MonthCost] = None
            for day in shared if partial or not missing else []:
                prices = {label: values[day] for label, values in table.items() if day in values}
                spent = [
                    self.month_cost(profile, provider, prices, index, segment, offers, None, partial)
                    for index in range(self.MONTHS[period])
                ]
                known = [month for month in spent if month is not None]
                if len(known) == self.MONTHS[period]:
                    points.append((day, sum(month[0] for month in known) * factor))
                    latest = known[0]
            costs.append(
                ProfileCost(
                    provider=provider,
                    points=points,
                    missing=missing,
                    breakdown=[(label, value * factor) for label, value in latest[2]] if latest else [],
                    region=region,
                    free_saved=latest[1] * factor if latest else 0.0,
                    substitutions=substitutions,
                )
            )
        missing = sorted({cost.provider.value for cost in costs if cost.missing})
        if missing:
            self.logger.warning(
                "Profile %r misses item prices at %d providers: %s.", profile.name, len(missing), ", ".join(missing)
            )
        self.logger.info(
            "Profile %r costed at %d provider regions (%d with a cost), per %s.",
            profile.name,
            len(costs),
            sum(1 for cost in costs if cost.points),
            period.value,
        )
        return costs
