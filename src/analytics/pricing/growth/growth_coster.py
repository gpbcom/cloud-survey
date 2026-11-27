from __future__ import annotations

# Standard Library Imports.
import calendar
from datetime import date
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Sequence, Tuple

# First Party Imports.
from analytics.pricing.compare.price_scale import PriceScale
from analytics.pricing.costing.workload_calculator import WorkloadCalculator
from models.cloud.enums import CloudProvider, FreeTierKind
from models.pricing.compare.region_choice import RegionChoice
from models.pricing.enums import GrowthGap, RegionAggregate
from models.pricing.growth.growth_line import GrowthLine
from models.pricing.growth.growth_scenario import GrowthScenario
from models.pricing.growth.growth_stage import GrowthStage
from models.pricing.growth.stage_prices import StagePrices
from models.pricing.profiles.free_offer import FreeOffer

type StageCost = Tuple[Optional[float], float, Optional[GrowthGap]]


class GrowthCoster:
    """Cost a growth scenario at a provider, month by month from the company's founding.

    Attributes:
        DAYS_PER_MONTH (ClassVar[float]): The days of a month, for the age of the account (its trials).
        calculator (WorkloadCalculator): Costs a stage's profile in a month.
        scale (PriceScale): Makes one value of the regions' costs.
        logger (Logger): The coster logger.

    Notes:
        - Each month runs the stage started last. During its ramp the cost moves linearly from the stage before
          (`ramp_months`).
        - A month within the stored history is priced at the prices of that month, and past it at the latest prices
          (`projected_from`).
        - A month without cost says why: a service of the stage not launched yet at the provider, no region allowed
          open yet, no price stored that month (before the archives), an item without price, or no region allowed
          at all.
        - The always-free quotas apply every month, the trials while the account is young, then the largest
          sign-up credit pays the bills until it is spent or expires.
    """

    DAYS_PER_MONTH: ClassVar[float] = 730 / 24

    def __init__(self, calculator: WorkloadCalculator, logger: Optional[Logger] = None) -> None:
        """Initialize the coster.

        Args:
            calculator (WorkloadCalculator): Costs a stage's profile in a month.
            logger (Optional[Logger]): The coster logger.
        """
        self.calculator = calculator
        self.logger = logger if logger else getLogger(__name__)
        self.scale = PriceScale(self.logger)

    ############################
    # Internal Helpers Methods #
    ############################

    def _month_end(self, founded: date, months: int) -> date:
        """Get the end of a month of the company's life.

        Args:
            founded (date): The founding.
            months (int): The months since the founding.

        Returns:
            date: The last day of that month.
        """
        index = founded.year * 12 + founded.month - 1 + months
        year, month = divmod(index, 12)
        return date(year, month + 1, calendar.monthrange(year, month + 1)[1])

    def _choice(self, choices: Dict[int, RegionChoice], year: int) -> Optional[RegionChoice]:
        """Get the regions chosen in a year.

        Args:
            choices (Dict[int, RegionChoice]): The regions chosen, by year.
            year (int): The year.

        Returns:
            Optional[RegionChoice]: The choice of that year, else of the latest year before, else of the first year.
        """
        before = [known for known in choices if known <= year]
        if before:
            return choices[max(before)]
        return choices[min(choices)] if choices else None

    def _priced_month(self, stage: StagePrices, month: date, partial: bool) -> Optional[date]:
        """Get the latest month, up to a month, every item of a stage is priced (or covered) in some region.

        Args:
            stage (StagePrices): The stage's prices.
            month (date): The latest month wanted.
            partial (bool): Whether one item priced is enough.

        Returns:
            Optional[date]: The month, `None` when there is none.
        """
        months = (
            [
                day
                for table in stage.tables.values()
                for day in (set.union if partial else set.intersection)(
                    *(self.calculator.covered(item, table) for item in stage.profile.items)
                )
                if day <= month
            ]
            if stage.profile.items
            else []
        )
        return max(months) if months else None

    def _stage_cost(
        self,
        provider: CloudProvider,
        stage: StagePrices,
        index: int,
        price_month: date,
        day: int,
        how: RegionAggregate,
        regions: Sequence[str],
        partial: bool,
    ) -> StageCost:
        """Cost a stage at a provider in a month.

        Args:
            provider (CloudProvider): The provider.
            stage (StagePrices): The stage's prices.
            index (int): The months since the stage started (its storage grows).
            price_month (date): The month whose prices apply.
            day (int): The days since the account opened (its trials).
            how (RegionAggregate): How the regions' costs make one.
            regions (Sequence[str]): The regions chosen that month (a region priced `global` is always read).
            partial (bool): Whether the items without price are left out.

        Returns:
            StageCost: The cost, what the free quotas saved, and why there is no cost (`None` with a cost).
        """
        launched = [launch for launch in stage.launches.values() if launch > price_month]
        if launched:
            return None, 0.0, GrowthGap.NOT_LAUNCHED
        costs: List[Tuple[float, float]] = []
        for region, table in stage.tables.items():
            if region not in regions and region != WorkloadCalculator.GLOBAL:
                continue
            prices = {label: values[price_month] for label, values in table.items() if price_month in values}
            month = self.calculator.month_cost(stage.profile, provider, prices, index, None, stage.offers, day, partial)
            if month is not None:
                costs.append((month[0], month[1]))
        if not costs:
            first = [min(values) for table in stage.tables.values() for values in table.values() if values]
            gap = GrowthGap.NOT_ARCHIVED if first and price_month < min(first) else GrowthGap.NOT_PRICED
            return None, 0.0, gap
        how = RegionAggregate.MEDIAN if how == RegionAggregate.BY_REGION else how
        return (
            self.scale.combine([cost for cost, _ in costs], how),
            self.scale.combine([saved for _, saved in costs], how),
            None,
        )

    def _credit(self, stages: Sequence[StagePrices]) -> Optional[FreeOffer]:
        """Get the largest sign-up credit of a provider.

        Args:
            stages (Sequence[StagePrices]): The stages' prices (their offers).

        Returns:
            Optional[FreeOffer]: The credit, `None` without.
        """
        credits = [offer for stage in stages for offer in stage.offers if offer.kind == FreeTierKind.CREDIT]
        return max(credits, key=lambda offer: offer.usd) if credits else None

    def _blend(self, current: GrowthStage, scenario: GrowthScenario, month: int) -> List[Tuple[GrowthStage, float]]:
        """Get the stages a month runs and their weights (the ramp from the stage before).

        Args:
            current (GrowthStage): The stage started last.
            scenario (GrowthScenario): The scenario.
            month (int): The months since the founding.

        Returns:
            List[Tuple[GrowthStage, float]]: Each stage and its weight, the weights summing to 1.
        """
        position = scenario.stages.index(current)
        if position == 0 or current.ramp_months == 0 or month >= current.start_month + current.ramp_months:
            return [(current, 1.0)]
        weight = (month - current.start_month + 1) / (current.ramp_months + 1)
        return [(scenario.stages[position - 1], 1 - weight), (current, weight)]

    ############################
    # Publicly Exposed Methods #
    ############################

    def cost(
        self,
        scenario: GrowthScenario,
        founded: date,
        provider: CloudProvider,
        stages: Dict[str, StagePrices],
        choices: Dict[int, RegionChoice],
        latest: date,
        how: RegionAggregate = RegionAggregate.MEDIAN,
        factor: float = 1.0,
        partial: bool = False,
    ) -> GrowthLine:
        """Cost a scenario at a provider.

        Args:
            scenario (GrowthScenario): The scenario.
            founded (date): The month the company is founded.
            provider (CloudProvider): The provider.
            stages (Dict[str, StagePrices]): The prices of each stage's profile at the provider, by profile name.
            choices (Dict[int, RegionChoice]): The regions chosen at the provider, by year.
            latest (date): The latest month of the stored history (later months are projected).
            how (RegionAggregate): How the costs of the regions chosen make one.
            factor (float): The factor of the redundancy.
            partial (bool): Whether the items without price are left out of a stage's cost.

        Returns:
            GrowthLine: The monthly and cumulative costs, what the free offers saved, and the months without cost.
        """
        credit = self._credit(list(stages.values()))
        remaining = credit.usd if credit else 0.0
        monthly: List[Tuple[date, float]] = []
        cumulative: List[Tuple[date, float]] = []
        gaps: List[Tuple[date, GrowthGap]] = []
        spent, saved_total, projected = 0.0, 0.0, None
        for month in range(scenario.horizon_months):
            end = self._month_end(founded, month)
            choice = self._choice(choices, min(end, latest).year)
            if choice is None or not choice.eligible():
                ever = any(known.eligible() for known in choices.values())
                gaps.append((end, GrowthGap.REGION_NOT_OPEN if ever else GrowthGap.NOT_ELIGIBLE))
                continue
            day = int(month * self.DAYS_PER_MONTH)
            current = [stage for stage in scenario.stages if stage.start_month <= month][-1]
            blend = self._blend(current, scenario, month)
            total, saved, gap = 0.0, 0.0, None
            for stage, weight in blend:
                prices = stages.get(stage.profile)
                if prices is None:
                    gap = GrowthGap.NOT_PRICED
                    break
                price_month = end if end <= latest else self._priced_month(prices, latest, partial)
                if price_month is None:
                    gap = GrowthGap.NOT_PRICED
                    break
                cost, quota, why = self._stage_cost(
                    provider, prices, month - stage.start_month, price_month, day, how, choice.regions, partial
                )
                if cost is None:
                    gap = why
                    break
                total += weight * cost
                saved += weight * quota
            if gap is not None:
                gaps.append((end, gap))
                continue
            total *= factor
            if credit is not None and remaining > 0 and credit.active(day):
                used = min(remaining, total)
                remaining -= used
                total -= used
                saved += used
            if end > latest and projected is None:
                projected = end
            spent += total
            saved_total += saved
            monthly.append((end, total))
            cumulative.append((end, spent))
        line = GrowthLine(
            provider=provider,
            regions=next((choice.label for choice in reversed(list(choices.values())) if choice.eligible()), ""),
            monthly=monthly,
            cumulative=cumulative,
            free_saved=saved_total,
            projected_from=projected,
            gaps=gaps,
        )
        if credit is not None and remaining > 0:
            self.logger.info(
                "%s: %.0f USD of its sign-up credit left unused (expired or not needed).", provider.value, remaining
            )
        if not monthly:
            self.logger.warning(
                "%s: no month of the scenario %r is costed (%d gaps).", provider.value, scenario.key, len(gaps)
            )
        self.logger.info(
            "%s: %d months of %r costed, %d without cost, %.0f USD spent.",
            provider.value,
            len(monthly),
            scenario.key,
            len(gaps),
            spent,
        )
        return line

    def per_year(self, points: Sequence[Tuple[date, float]], founded: date) -> List[Tuple[date, float]]:
        """Sum monthly costs per company year (the twelve months from each anniversary of the founding).

        Args:
            points (Sequence[Tuple[date, float]]): The monthly costs.
            founded (date): The founding.

        Returns:
            List[Tuple[date, float]]: The cost of each company year, dated at its last month.
        """
        years: Dict[int, Tuple[date, float]] = {}
        start = founded.year * 12 + founded.month
        for month, value in points:
            year = (month.year * 12 + month.month - start) // 12
            last, total = years.get(year, (month, 0.0))
            years[year] = (max(last, month), total + value)
        return [years[year] for year in sorted(years)]
