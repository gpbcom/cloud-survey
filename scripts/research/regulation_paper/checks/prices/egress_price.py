from __future__ import annotations

# Standard Library Imports.
from logging import Logger
from statistics import median
from typing import ClassVar, List, Optional, Tuple

# First Party Imports.
from scripts.research.regulation_paper.checks.claim import ClaimCheck
from scripts.research.regulation_paper.checks.pricing.offer_prices import OfferPrices, Point
from scripts.research.regulation_paper.db.database import Database
from scripts.research.regulation_paper.models.enums import PolicyEvent, Verdict
from scripts.research.regulation_paper.models.offers.offer_spec import OfferSpec
from scripts.research.regulation_paper.models.paper.claim_spec import ClaimSpec
from scripts.research.regulation_paper.models.paper.spec import PaperSpec
from scripts.research.regulation_paper.models.providers.provider_directory import ProviderDirectory
from scripts.research.regulation_paper.models.result.claim_result import ClaimResult
from scripts.research.regulation_paper.models.result.evidence_series import EvidenceSeries


class EgressPriceCheck(ClaimCheck):
    """Test whether egress prices fell as much as the paper says.

    The list cost of a monthly volume is compared at every provider of `offers.yaml` whose price history covers the
    paper's years.

    Attributes:
        HISTORY_MONTHS (ClassVar[int]): The months of history an offer needs to be drawn.
        prices (OfferPrices): Each provider's egress and storage prices.
    """

    HISTORY_MONTHS: ClassVar[int] = 12

    def __init__(
        self,
        database: Database,
        paper: PaperSpec,
        providers: ProviderDirectory,
        prices: OfferPrices,
        logger: Optional[Logger] = None,
    ) -> None:
        """Initialize the check.

        Args:
            database (Database): The open database.
            paper (PaperSpec): The paper, its claims and its dated events.
            providers (ProviderDirectory): The display name and colour of each provider.
            prices (OfferPrices): Each provider's egress and storage prices.
            logger (Optional[Logger]): The check logger.
        """
        super().__init__(database, paper, providers, logger)
        self.prices = prices

    ############################
    # Internal Helpers Methods #
    ############################

    def _average(self, offer: OfferSpec, volume: float) -> List[Point]:
        """Get the monthly average list price of a volume of egress.

        Args:
            offer (OfferSpec): The provider's egress offer.
            volume (float): The volume, in GiB a month.

        Returns:
            List[Point]: US dollars per GiB, every tier and free allowance applied, each month with a price.
        """
        self.logger.debug("Get the monthly average list price of a volume of egress (volume=%s).", volume)
        return self.prices.series(offer, lambda schedule, month: schedule.cost(volume, offer.free_gib(month)) / volume)

    def _in(self, points: List[Point], year: int, last: bool) -> Optional[float]:
        """Get the value of a series in a year.

        Args:
            points (List[Point]): The series.
            year (int): The year.
            last (bool): Whether its last month is taken, else its first.

        Returns:
            Optional[float]: The value, `None` when the series has no month in the year.
        """
        self.logger.debug("Get the value of a series in a year (points=%d, year=%s, last=%s).", len(points), year, last)
        values = [value for month, value in points if month.year == year]
        if not values:
            return None
        return values[-1] if last else values[0]

    ############################
    # Publicly Exposed Methods #
    ############################

    async def run(self, claim: ClaimSpec) -> ClaimResult:
        """Test the claim: supported when the providers' median change reaches 80% of the paper's fall.

        Only the providers whose prices cover the paper's years are counted.

        Args:
            claim (ClaimSpec): The claim, with `start_year`, `end_year`, `paper_change` (%) and `volume_gib`.

        Returns:
            ClaimResult: What the providers' list prices say of it.

        Raises:
            DatabaseError: If the prices cannot be read.
            KeyError: If `claims.yaml` misses a parameter.
        """
        self.logger.info("Test the claim: supported when the providers' median change reaches 80% of the paper's fall.")
        await self.prices.load()
        volume, paper_change = claim.parameter("volume_gib"), claim.parameter("paper_change")
        first_year, last_year = int(claim.parameter("start_year")), int(claim.parameter("end_year"))
        tb = volume / 1024
        method = (
            f"List cost of {tb:.0f} TB of internet egress a month at each provider of offers.yaml, every tier and "
            f"free allowance applied, from the first month of {first_year} to the last of {last_year}."
        )
        changes: List[Tuple[OfferSpec, float, float, float]] = []
        series: List[EvidenceSeries] = []
        recent: List[Tuple[OfferSpec, float]] = []
        for offer in self.prices.catalog.egress:
            points = self._average(offer, volume)
            if not points:
                continue
            start, end = self._in(points, first_year, False), self._in(points, last_year, True)
            if start is not None and end is not None and start > 0:
                changes.append((offer, start, end, (end / start - 1) * 100))
            if len(points) >= self.HISTORY_MONTHS:
                series.append(EvidenceSeries(label=self._name(offer.provider), provider=offer.provider, points=points))
            else:
                recent.append((offer, points[-1][1]))
        if not changes:
            return self._result(
                claim,
                Verdict.NOT_TESTABLE,
                f"No provider's egress price history covers {first_year} and {last_year}.",
                f"Add to offers.yaml a provider whose egress prices are stored for {first_year}-{last_year}.",
                method,
            )
        typical = median(change for _, _, _, change in changes)
        verdict = Verdict.SUPPORTED if typical <= paper_change * 0.8 else Verdict.NOT_CONFIRMED
        each = ", ".join(f"{self._name(offer.provider)} {change:+.1f}%" for offer, _, _, change in changes)
        finding = (
            f"The list cost of {tb:.0f} TB of egress a month moved a median {typical:+.1f}% from {first_year} to "
            f"{last_year} at the {len(changes)} providers whose prices are stored for both years ({each}), "
            f"not {paper_change:+.0f}%. The paper's figure is a realised price (discounts, volume mix), which only "
            "the providers' books show."
        )
        if recent:
            newer = ", ".join(f"{self._name(offer.provider)} ${value * volume:,.0f}" for offer, value in recent)
            finding += f" Priced only recently, so outside the test: {newer} for {tb:.0f} TB."
        return self._result(
            claim,
            verdict,
            f"Median change of {tb:.0f} TB/month, {first_year}→{last_year}: {typical:+.1f}% ({len(changes)} providers)",
            finding,
            method,
            caveats=[
                "List prices only: private pricing and volume discounts, which the paper's realised prices include, "
                "are not public.",
                "One region or one price table per provider (offers.yaml); scraped pages are read at the month "
                "they were archived.",
                "The paper's cost side (the providers' network costs) cannot be checked at all.",
            ],
            sources=[f"{offer.provider}: {offer.label} (service_prices)" for offer in self.prices.catalog.egress],
            chart_title=f"Internet egress list price, average for {tb:.0f} TB a month",
            unit="$/GB",
            series=series,
            events=self._events(PolicyEvent.AWS_FREE_TIER, PolicyEvent.AWS_EXIT_WAIVER, PolicyEvent.DATA_ACT_APPLIES),
        )
