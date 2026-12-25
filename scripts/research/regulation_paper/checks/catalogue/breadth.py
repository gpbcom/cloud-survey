from __future__ import annotations

# Standard Library Imports.
from logging import Logger
from typing import ClassVar, Dict, List, Optional, Tuple

# First Party Imports.
from scripts.research.regulation_paper.checks.claim import ClaimCheck
from scripts.research.regulation_paper.db.database import Database
from scripts.research.regulation_paper.models.enums import PaperProvider, ProviderMetric, Verdict
from scripts.research.regulation_paper.models.paper.claim_spec import ClaimSpec
from scripts.research.regulation_paper.models.paper.spec import PaperSpec
from scripts.research.regulation_paper.models.providers.provider_directory import ProviderDirectory
from scripts.research.regulation_paper.models.result.claim_result import ClaimResult
from scripts.research.regulation_paper.models.result.evidence_bar import EvidenceBar


class BreadthCheck(ClaimCheck):
    """Test whether the five providers the paper names each list more than 200 products (catalogues).

    Every provider counted is drawn beside them, and the verdict covers the five.

    Attributes:
        PROVIDERS (ClassVar[List[str]]): The providers the paper names, which the verdict covers.
    """

    PROVIDERS: ClassVar[List[str]] = [
        PaperProvider.AWS,
        PaperProvider.AZURE,
        PaperProvider.GCP,
        PaperProvider.IBM,
        PaperProvider.ORACLE,
    ]

    def __init__(
        self, database: Database, paper: PaperSpec, providers: ProviderDirectory, logger: Optional[Logger] = None
    ) -> None:
        """Initialize the check.

        Args:
            database (Database): The open database.
            paper (PaperSpec): The paper, its claims and its dated events.
            providers (ProviderDirectory): The display name and colour of each provider.
            logger (Optional[Logger]): The check logger.
        """
        super().__init__(database, paper, providers, logger)

    ############################
    # Publicly Exposed Methods #
    ############################

    async def run(self, claim: ClaimSpec) -> ClaimResult:
        """Test the claim: supported when the five the paper names all exceed the threshold, partly when some do.

        Args:
            claim (ClaimSpec): The claim, with its `threshold` of products.

        Returns:
            ClaimResult: What the catalogues say of it.

        Raises:
            DatabaseError: If the measures cannot be read.
            KeyError: If `claims.yaml` misses the threshold.
        """
        self.logger.info(
            "Test the claim: supported when the five the paper names all exceed the threshold, partly when some do."
        )
        threshold = claim.parameter("threshold")
        latest: Dict[str, Tuple[str, float]] = {}
        for value in await self.market.metrics(ProviderMetric.PRODUCTS):
            if value.provider not in latest or value.period > latest[value.provider][0]:
                latest[value.provider] = (value.period, value.value)
        method = (
            "Products listed in each provider's crawled catalogue, latest quarter; the verdict covers the five "
            "providers the paper names."
        )
        named = {provider: latest[provider] for provider in self.PROVIDERS if provider in latest}
        if not named:
            return self._result(claim, Verdict.NOT_TESTABLE, "No catalogue counted for these providers.", "", method)
        above = [provider for provider, (_, count) in named.items() if count > threshold]
        below = [provider for provider in named if provider not in above]
        if len(above) == len(named):
            verdict = Verdict.SUPPORTED
        else:
            verdict = Verdict.PARTLY_SUPPORTED if above else Verdict.CONTRADICTED
        names = ", ".join(f"{self._name(p)} ({named[p][1]:.0f})" for p in below)
        others = [provider for provider, (_, count) in latest.items() if provider not in named and count > threshold]
        finding = f"{len(above)} of the {len(named)} providers the paper names list more than {threshold:.0f} products."
        if below:
            finding += f" Below: {names}."
        finding += f" Of the {len(latest) - len(named)} other providers counted, {len(others)} pass {threshold:.0f}" + (
            f": {', '.join(self._name(p) for p in others)}." if others else "."
        )
        return self._result(
            claim,
            verdict,
            f"{len(above)} of the paper's {len(named)} above {threshold:.0f} products "
            f"({len(latest)} providers counted)",
            finding,
            method,
            caveats=[
                "A catalogue's count depends on how the provider splits its offer: IBM and Oracle group features "
                "into fewer products than AWS.",
                "The count measures breadth, not how different the products are from the rivals' ones.",
            ],
            sources=["The crawled product catalogues (provider_metrics, products)"],
            chart_title="Products listed in the catalogue",
            unit="products",
            bars=[
                EvidenceBar(
                    label=self._name(provider),
                    value=count,
                    provider=provider,
                    note=period + (" · named by the paper" if provider in named else ""),
                )
                for provider, (period, count) in sorted(latest.items(), key=lambda item: -item[1][1])
            ],
            reference=threshold,
            reference_label=f"Paper: {threshold:.0f}",
        )
