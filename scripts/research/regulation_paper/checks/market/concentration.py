from __future__ import annotations

# Standard Library Imports.
from logging import Logger
from typing import ClassVar, List, Optional

# First Party Imports.
from scripts.research.regulation_paper.checks.claim import ClaimCheck
from scripts.research.regulation_paper.checks.market.synergy_shares import SynergyShares
from scripts.research.regulation_paper.db.database import Database
from scripts.research.regulation_paper.models.data.share_value import ShareValue
from scripts.research.regulation_paper.models.enums import MarketArea, SynergyLabel, Verdict
from scripts.research.regulation_paper.models.paper.claim_spec import ClaimSpec
from scripts.research.regulation_paper.models.paper.spec import PaperSpec
from scripts.research.regulation_paper.models.providers.provider_directory import ProviderDirectory
from scripts.research.regulation_paper.models.result.claim_result import ClaimResult
from scripts.research.regulation_paper.models.result.evidence_series import EvidenceSeries


class ConcentrationCheck(ClaimCheck):
    """Test whether the big cloud providers hold a majority of the European market (Synergy).

    Attributes:
        EUROPE (ClassVar[MarketArea]): The area of the European shares.
        shares (SynergyShares): Reads the Synergy shares.
    """

    EUROPE: ClassVar[MarketArea] = MarketArea.EUROPE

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
        self.shares = SynergyShares(self.market, self.logger)

    ############################
    # Internal Helpers Methods #
    ############################

    def _series(self, label: str, values: List[ShareValue]) -> EvidenceSeries:
        """Draw a share over time.

        Args:
            label (str): The legend.
            values (List[ShareValue]): The shares, oldest first.

        Returns:
            EvidenceSeries: The series, dashed when every value is an estimate.
        """
        self.logger.debug("Draw a share over time (label=%s, values=%d).", label, len(values))
        return EvidenceSeries(
            label=label,
            points=[(value.period, value.value) for value in values],
            dashed=all(value.estimate for value in values),
        )

    ############################
    # Publicly Exposed Methods #
    ############################

    async def run(self, claim: ClaimSpec) -> ClaimResult:
        """Test the claim: contradicted when the big three hold a majority of the European market.

        Args:
            claim (ClaimSpec): The claim, with its `majority` threshold, in percent.

        Returns:
            ClaimResult: What the Synergy shares say of it.

        Raises:
            DatabaseError: If the shares cannot be read.
            KeyError: If `claims.yaml` misses the threshold.
        """
        self.logger.info("Test the claim: contradicted when the big three hold a majority of the European market.")
        majority = claim.parameter("majority")
        big = await self.shares.values(self.EUROPE, SynergyLabel.BIG_THREE)
        european = await self.shares.values(self.EUROPE, SynergyLabel.EUROPEAN_PROVIDERS)
        method = "Share of European cloud infrastructure revenue held by Amazon, Microsoft and Google (Synergy)."
        if not big:
            return self._result(claim, Verdict.NOT_TESTABLE, "No Synergy share of the big three in Europe.", "", method)
        latest = big[-1]
        verdict = Verdict.CONTRADICTED if latest.value > majority else Verdict.SUPPORTED
        observed = f"Big three: {latest.value:.0f}% of the EU market ({latest.period.year})"
        finding = (
            f"Synergy puts Amazon, Microsoft and Google at {latest.value:.0f}% of European cloud infrastructure "
            f"revenue in {latest.period.year}: "
            + (
                "a majority, unlike the paper's 32% for the top two."
                if verdict == Verdict.CONTRADICTED
                else "no majority."
            )
        )
        if european:
            first, last = european[0], european[-1]
            observed += f"; European providers {first.value:.0f}% → {last.value:.0f}%"
            finding += (
                f" European providers' share fell from {first.value:.0f}% ({first.period.year}) "
                f"to {last.value:.0f}% ({last.period.year})."
            )
        return self._result(
            claim,
            verdict,
            observed,
            finding,
            method,
            caveats=[
                "Definitions differ: Synergy counts IaaS, PaaS and hosted private cloud; the paper's IDC figure counts "
                "every public cloud service, SaaS included (Microsoft 365, Salesforce…), which dilutes the "
                "hyperscalers.",
                "The paper's figure covers the top two; Synergy publishes the big three together.",
                "European providers' shares are estimates read from Synergy's charts (dashed).",
            ],
            sources=["Synergy Research Group press releases and charts, Europe, 2017-2024 (market_shares)"],
            chart_title="Share of European cloud infrastructure revenue",
            unit="%",
            series=[self._series("Big three", big), self._series("European providers", european)],
            reference=majority,
            reference_label="Majority",
        )
