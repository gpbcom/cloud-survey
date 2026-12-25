from __future__ import annotations

# Standard Library Imports.
from datetime import timedelta
from logging import Logger
from statistics import median
from typing import ClassVar, List, Optional, Tuple

# First Party Imports.
from scripts.research.regulation_paper.checks.claim import ClaimCheck
from scripts.research.regulation_paper.checks.pricing.offer_prices import OfferPrices
from scripts.research.regulation_paper.db.database import Database
from scripts.research.regulation_paper.models.enums import PolicyEvent, Verdict
from scripts.research.regulation_paper.models.offers.offer_spec import OfferSpec
from scripts.research.regulation_paper.models.paper.claim_spec import ClaimSpec
from scripts.research.regulation_paper.models.paper.spec import PaperSpec
from scripts.research.regulation_paper.models.providers.provider_directory import ProviderDirectory
from scripts.research.regulation_paper.models.result.claim_result import ClaimResult
from scripts.research.regulation_paper.models.result.evidence_series import EvidenceSeries


class StorageShiftCheck(ClaimCheck):
    """Test the paper's prediction that egress costs move into storage prices once egress fees go.

    The standard object storage price of every provider of `offers.yaml` priced before the first exit waiver is
    compared with its latest one.

    Attributes:
        HISTORY_MONTHS (ClassVar[int]): The months of history an offer needs to be drawn.
        WAIVERS (ClassVar[List[PolicyEvent]]): The waivers of exit egress fees.
        prices (OfferPrices): Each provider's egress and storage prices.
    """

    HISTORY_MONTHS: ClassVar[int] = 12
    WAIVERS: ClassVar[List[PolicyEvent]] = [
        PolicyEvent.GCP_EXIT_WAIVER,
        PolicyEvent.AWS_EXIT_WAIVER,
        PolicyEvent.AZURE_EXIT_WAIVER,
    ]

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
    # Publicly Exposed Methods #
    ############################

    async def run(self, claim: ClaimSpec) -> ClaimResult:
        """Test the prediction: supported when the median storage price rose by `rise_pct` after the first waiver.

        Contradicted when it fell as much.

        Args:
            claim (ClaimSpec): The claim, with its `rise_pct` threshold.

        Returns:
            ClaimResult: What the providers' list prices say of it.

        Raises:
            DatabaseError: If the prices cannot be read.
            KeyError: If `claims.yaml` misses the threshold.
        """
        self.logger.info(
            "Test the prediction: supported when the median storage price rose by `rise_pct` after the first waiver."
        )
        await self.prices.load()
        rise = claim.parameter("rise_pct")
        waivers = self._events(*self.WAIVERS)
        method = (
            "First tier of standard object storage at each provider of offers.yaml, the month before the first exit "
            "waiver and its latest month."
        )
        if not waivers:
            return self._result(claim, Verdict.NOT_TESTABLE, "claims.yaml dates no egress waiver.", "", method)
        before_day = (waivers[0].day.replace(day=1) - timedelta(days=1)).replace(day=1)
        changes: List[Tuple[OfferSpec, float, float, float]] = []
        series: List[EvidenceSeries] = []
        for offer in self.prices.catalog.storage:
            points = self.prices.series(offer, lambda schedule, _: schedule.first_paid() or 0.0)
            before = self.prices.schedule(offer, before_day).first_paid()
            if points and before:
                changes.append((offer, before, points[-1][1], (points[-1][1] / before - 1) * 100))
            if len(points) >= self.HISTORY_MONTHS:
                series.append(EvidenceSeries(label=self._name(offer.provider), provider=offer.provider, points=points))
        if not changes:
            return self._result(
                claim,
                Verdict.NOT_TESTABLE,
                f"No provider's storage price is stored before {before_day:%b %Y}.",
                "Add to offers.yaml a provider whose storage prices are stored before the waivers.",
                method,
            )
        typical = median(change for _, _, _, change in changes)
        if typical >= rise:
            verdict = Verdict.SUPPORTED
        else:
            verdict = Verdict.CONTRADICTED if typical <= -rise else Verdict.NOT_CONFIRMED
        each = ", ".join(
            f"{self._name(offer.provider)} ${before:.4f} → ${after:.4f} ({change:+.0f}%)"
            for offer, before, after, change in changes
        )
        finding = (
            f"Standard object storage moved a median {typical:+.1f}% per GB-month at the {len(changes)} providers "
            f"priced since {before_day:%b %Y}, through the exit waivers and the Data Act: {each}."
        )
        if verdict == Verdict.NOT_CONFIRMED:
            finding += " No sign yet of egress costs moving into storage prices."
        banned = self.paper.event(PolicyEvent.SWITCHING_CHARGES_BANNED)
        if banned is not None:
            finding += f" The full ban on switching charges only starts on {banned.day:%d %B %Y}."
        return self._result(
            claim,
            verdict,
            f"Median storage price change since {before_day:%b %Y}: {typical:+.1f}% ({len(changes)} providers)",
            finding,
            method,
            caveats=[
                "The waivers so far cover a full exit, on request: the paper's case, where every egress fee is "
                "banned, has not happened yet.",
                "List prices of one region per provider; a cost shift could also come through new fees or smaller "
                "discounts, which list prices do not show.",
            ],
            sources=[f"{offer.provider}: {offer.label} (service_prices)" for offer in self.prices.catalog.storage],
            chart_title="Standard object storage list price, first tier",
            unit="$/GB-month",
            series=series,
            events=self._events(*self.WAIVERS, PolicyEvent.DATA_ACT_APPLIES, PolicyEvent.SWITCHING_CHARGES_BANNED),
        )
