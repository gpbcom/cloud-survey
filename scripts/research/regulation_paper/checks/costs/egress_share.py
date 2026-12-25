from __future__ import annotations

# Standard Library Imports.
from logging import Logger
from statistics import median
from typing import Dict, List, Optional, Set, Tuple

# First Party Imports.
from scripts.research.regulation_paper.checks.claim import ClaimCheck
from scripts.research.regulation_paper.checks.costs.use_case_coster import UseCaseCoster
from scripts.research.regulation_paper.checks.pricing.offer_prices import OfferPrices
from scripts.research.regulation_paper.db.database import Database
from scripts.research.regulation_paper.models.enums import Verdict
from scripts.research.regulation_paper.models.paper.claim_spec import ClaimSpec
from scripts.research.regulation_paper.models.paper.spec import PaperSpec
from scripts.research.regulation_paper.models.providers.provider_directory import ProviderDirectory
from scripts.research.regulation_paper.models.result.claim_result import ClaimResult
from scripts.research.regulation_paper.models.result.evidence_bar import EvidenceBar


class EgressShareCheck(ClaimCheck):
    """Test whether moving every stored byte out of a provider costs under 0.4% of a year's bill.

    The use cases of the database are priced from the stored list prices. Every provider the use cases are priced at
    and `offers.yaml` gives an egress price for is tested.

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
    # Publicly Exposed Methods #
    ############################

    async def run(self, claim: ClaimSpec) -> ClaimResult:
        """Test the claim: supported up to `threshold_pct` of a year's bill, partly up to `partly_pct`.

        The median export of every use case at every provider is compared with the thresholds.

        Args:
            claim (ClaimSpec): The claim, with `threshold_pct` and `partly_pct`.

        Returns:
            ClaimResult: What the use cases say of it.

        Raises:
            DatabaseError: If the prices cannot be read.
            KeyError: If `claims.yaml` misses a parameter.
        """
        self.logger.info("Test the claim: supported up to `threshold_pct` of a year's bill, partly up to `partly_pct`.")
        threshold, partly = claim.parameter("threshold_pct"), claim.parameter("partly_pct")
        priced = await self.coster.costs()
        await self.prices.load()
        method = (
            "For each use case of the database at each provider it is priced at: every stored GiB sent once to the "
            "internet at the provider's latest list egress tiers (offers.yaml), against twelve months of its list "
            "cost."
        )
        shares: Dict[str, List[Tuple[str, float]]] = {}
        unpriced: Set[str] = set()
        for cost in priced.costs:
            if cost.stored_gib <= 0:
                continue
            export = self.prices.export_cost(cost.provider, cost.stored_gib)
            if export is None:
                unpriced.add(cost.provider)
                continue
            shares.setdefault(cost.provider, []).append((cost.profile, export / (12 * cost.monthly_usd) * 100))
        every = [share for rows in shares.values() for _, share in rows]
        if not every:
            return self._result(
                claim,
                Verdict.NOT_TESTABLE,
                "No use case storing data is priced at a provider with an egress price.",
                "Add the providers' egress offers to offers.yaml.",
                method,
            )
        typical = median(every)
        if typical <= threshold:
            verdict = Verdict.SUPPORTED
        else:
            verdict = Verdict.PARTLY_SUPPORTED if typical <= partly else Verdict.CONTRADICTED
        above = sum(1 for share in every if share > threshold)
        worst_provider, (worst_profile, worst) = max(
            ((provider, max(rows, key=lambda row: row[1])) for provider, rows in shares.items()),
            key=lambda pair: pair[1][1],
        )
        finding = (
            f"Exporting all its data once costs a median {typical:.2f}% of a year's bill across {len(every)} use "
            f"cases priced at {len(shares)} providers ({above} above {threshold:.1f}%). The highest is "
            f"{worst_profile} at {self._name(worst_provider)}, {worst:.1f}%: storage-heavy workloads pay most, "
            "because their bill is mostly the storage they would move."
        )
        if unpriced:
            names = ", ".join(sorted(self._name(provider) for provider in unpriced))
            finding += f" Left out, without egress price in offers.yaml: {names}."
        bars = [
            EvidenceBar(
                label=self._name(provider),
                value=median(share for _, share in rows),
                provider=provider,
                note=f"{len(rows)} use cases · max {max(share for _, share in rows):.1f}%",
            )
            for provider, rows in shares.items()
        ]
        return self._result(
            claim,
            verdict,
            f"Median {typical:.2f}% of a year's bill ({len(every)} use cases, {len(shares)} providers)",
            finding,
            method,
            caveats=[
                "List prices; a negotiated discount lowers the bill and the egress alike.",
                "A use case's bill is priced item by item at the provider's cheapest matching price in any region; "
                "a provider missing the price of one item is left out of that use case.",
                *self._unpriced(priced.unpriced),
                "AWS, Google Cloud and Azure now waive the egress of a customer leaving altogether, on request: the "
                "share shown is the fee the paper discussed, not what a full exit costs there today.",
                "Use cases are the project's archetypes, not real customers; databases are counted at their stored "
                "volume.",
            ],
            sources=[
                f"{priced.profiles} use cases (usage_profiles), priced on {priced.day:%d %b %Y} from service_prices",
                "Each provider's internet egress tiers, offers.yaml (service_prices)",
            ],
            chart_title="One-time export of all stored data, median share of a year's bill per provider",
            unit="%",
            bars=sorted(bars, key=lambda bar: -bar.value),
            reference=threshold,
            reference_label=f"Paper: {threshold:.1f}%",
        )
