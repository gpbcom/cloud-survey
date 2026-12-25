from __future__ import annotations

# Standard Library Imports.
from logging import Logger
from statistics import median
from typing import Dict, List, Optional, Tuple

# First Party Imports.
from scripts.research.regulation_paper.checks.claim import ClaimCheck
from scripts.research.regulation_paper.checks.costs.use_case_coster import UseCaseCoster
from scripts.research.regulation_paper.checks.pricing.offer_prices import OfferPrices
from scripts.research.regulation_paper.db.database import Database
from scripts.research.regulation_paper.models.costs.profile_cost import ProfileCost
from scripts.research.regulation_paper.models.enums import Verdict
from scripts.research.regulation_paper.models.paper.claim_spec import ClaimSpec
from scripts.research.regulation_paper.models.paper.spec import PaperSpec
from scripts.research.regulation_paper.models.providers.provider_directory import ProviderDirectory
from scripts.research.regulation_paper.models.result.claim_result import ClaimResult
from scripts.research.regulation_paper.models.result.evidence_bar import EvidenceBar


class SwitchingSavingsCheck(ClaimCheck):
    """Test whether switching saves more than the egress it costs.

    The use cases of the database are priced from the stored list prices. For each use case: the price spread
    between the providers, and the months of savings that repay a one-time export from every dearer provider.

    Attributes:
        coster (UseCaseCoster): Prices the use cases from the stored prices.
        prices (OfferPrices): Each provider's egress and storage prices.
    """

    def __init__(
        self,
        database: Database,
        paper: PaperSpec,
        providers: ProviderDirectory,
        coster: UseCaseCoster,
        prices: OfferPrices,
        logger: Optional[Logger] = None,
    ) -> None:
        """Initialize the check.

        Args:
            database (Database): The open database.
            paper (PaperSpec): The paper, its claims and its dated events.
            providers (ProviderDirectory): The display name and colour of each provider.
            coster (UseCaseCoster): Prices the use cases from the stored prices.
            prices (OfferPrices): Each provider's egress and storage prices.
            logger (Optional[Logger]): The check logger.
        """
        super().__init__(database, paper, providers, logger)
        self.coster = coster
        self.prices = prices

    ############################
    # Internal Helpers Methods #
    ############################

    def _by_profile(self, costs: List[ProfileCost]) -> Dict[str, Dict[str, ProfileCost]]:
        """Group the costs by use case.

        Args:
            costs (List[ProfileCost]): The cost of each use case and provider.

        Returns:
            Dict[str, Dict[str, ProfileCost]]: The cost at each provider, for the use cases priced at two
                providers or more.
        """
        self.logger.debug("Group the costs by use case (costs=%d).", len(costs))
        grouped: Dict[str, Dict[str, ProfileCost]] = {}
        for cost in costs:
            grouped.setdefault(cost.profile, {})[cost.provider] = cost
        return {profile: providers for profile, providers in grouped.items() if len(providers) >= 2}

    def _paybacks(self, providers: Dict[str, ProfileCost], cheapest: ProfileCost) -> List[float]:
        """Get the months of savings that repay leaving each dearer provider of a use case for the cheapest.

        Args:
            providers (Dict[str, ProfileCost]): The cost of the use case at each provider.
            cheapest (ProfileCost): Its cost at the cheapest provider.

        Returns:
            List[float]: The months, for each dearer provider with an egress price.
        """
        self.logger.debug(
            "Get the months of savings that repay leaving each dearer provider of a use case for the cheapest "
            "(providers=%d).",
            len(providers),
        )
        months: List[float] = []
        for cost in providers.values():
            export = self.prices.export_cost(cost.provider, cost.stored_gib)
            if export is not None and cost.monthly_usd > cheapest.monthly_usd:
                months.append(export / (cost.monthly_usd - cheapest.monthly_usd))
        return months

    ############################
    # Publicly Exposed Methods #
    ############################

    async def run(self, claim: ClaimSpec) -> ClaimResult:
        """Test the claim: supported when enough moves to the cheapest provider repay the export within a year.

        Supported from `supported_share` of the moves from a dearer provider, partly from `partly_share`.

        Args:
            claim (ClaimSpec): The claim, with `supported_share` and `partly_share`.

        Returns:
            ClaimResult: What the use cases say of it.

        Raises:
            DatabaseError: If the prices cannot be read.
            KeyError: If `claims.yaml` misses a parameter.
        """
        self.logger.info(
            "Test the claim: supported when enough moves to the cheapest provider repay the export within a year."
        )
        supported, partly = claim.parameter("supported_share"), claim.parameter("partly_share")
        priced = await self.coster.costs()
        await self.prices.load()
        method = (
            "For each use case priced at two providers or more: the spread between the dearest and the cheapest "
            "list cost, and for each dearer provider with an egress price (offers.yaml), the months of savings that "
            "repay a one-time export of its data to the cheapest."
        )
        grouped = self._by_profile(priced.costs)
        if not grouped:
            return self._result(claim, Verdict.NOT_TESTABLE, "No use case is priced at two providers.", "", method)
        bars: List[EvidenceBar] = []
        spreads: List[float] = []
        paybacks: List[Tuple[str, float]] = []
        for profile, providers in sorted(grouped.items()):
            cheapest = min(providers.values(), key=lambda cost: cost.monthly_usd)
            dearest = max(cost.monthly_usd for cost in providers.values())
            spread = (dearest / cheapest.monthly_usd - 1) * 100
            spreads.append(spread)
            months = self._paybacks(providers, cheapest)
            paybacks.extend((profile, month) for month in months)
            note = f"{len(providers)} providers · cheapest: {self._name(cheapest.provider)}"
            if months:
                note += f" · export repaid within a year from {sum(1 for m in months if m <= 12)} of {len(months)}"
            bars.append(EvidenceBar(label=profile, value=spread, provider=cheapest.provider, note=note))
        typical = median(spreads)
        observed = (
            f"Spread median {typical:.0f}% (range {min(spreads):.0f}-{max(spreads):.0f}%, {len(spreads)} use cases)"
        )
        sources = [
            f"{priced.profiles} use cases (usage_profiles), priced on {priced.day:%d %b %Y} from service_prices",
            "Each provider's internet egress tiers, offers.yaml (service_prices)",
        ]
        if not paybacks:
            return self._result(
                claim,
                Verdict.NOT_TESTABLE,
                observed,
                "No dearer provider of a use case has an egress price in offers.yaml: no export can be priced.",
                method,
                sources=sources,
            )
        repaid = sum(1 for _, months in paybacks if months <= 12)
        ratio = repaid / len(paybacks)
        if ratio >= supported:
            verdict = Verdict.SUPPORTED
        else:
            verdict = Verdict.PARTLY_SUPPORTED if ratio >= partly else Verdict.CONTRADICTED
        finding = (
            f"Between the dearest and the cheapest provider of a use case, list costs differ by a median "
            f"{typical:.0f}% ({min(spreads):.0f}% to {max(spreads):.0f}%; the paper reports 7% to 222%). Moving to "
            f"the cheapest repays a full export within a year in {repaid} of {len(paybacks)} moves from a dearer "
            f"provider (median {median(months for _, months in paybacks):.1f} months)."
        )
        return self._result(
            claim,
            verdict,
            observed + f"; export repaid within a year in {repaid} of {len(paybacks)} moves",
            finding,
            method,
            caveats=[
                "List prices, each item at the provider's cheapest matching price in any region (offers.yaml for "
                "storage and egress, the database's concept mapping for the rest); migration work, retraining and "
                "contract terms, the larger switching costs, are not priced.",
                "Only the providers pricing every item of a use case are compared, which leaves some out of some "
                "use cases.",
                "A dearer provider without egress price in offers.yaml counts in the spread, not in the moves.",
                *self._unpriced(priced.unpriced),
            ],
            sources=sources,
            chart_title="Price spread between the dearest and the cheapest provider of each use case",
            unit="%",
            bars=sorted(bars, key=lambda bar: -bar.value),
        )
