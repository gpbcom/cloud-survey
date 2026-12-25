from __future__ import annotations

# Standard Library Imports.
from datetime import date
from logging import Logger
from typing import ClassVar, Dict, List, Optional

# First Party Imports.
from scripts.research.regulation_paper.checks.claim import ClaimCheck
from scripts.research.regulation_paper.checks.market.synergy_shares import SynergyShares
from scripts.research.regulation_paper.db.database import Database
from scripts.research.regulation_paper.models.data.share_value import ShareValue
from scripts.research.regulation_paper.models.enums import MarketArea, PaperProvider, SynergyLabel, Verdict
from scripts.research.regulation_paper.models.paper.claim_spec import ClaimSpec
from scripts.research.regulation_paper.models.paper.spec import PaperSpec
from scripts.research.regulation_paper.models.providers.provider_directory import ProviderDirectory
from scripts.research.regulation_paper.models.result.claim_result import ClaimResult
from scripts.research.regulation_paper.models.result.evidence_series import EvidenceSeries


class ShareTrendCheck(ClaimCheck):
    """Test whether AWS's world share fell as fast as the paper says (Synergy).

    Attributes:
        WORLD (ClassVar[MarketArea]): The area of the world shares.
        shares (SynergyShares): Reads the Synergy shares.
    """

    WORLD: ClassVar[MarketArea] = MarketArea.WORLD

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

    def _year_end(self, values: List[ShareValue], year: int) -> Optional[ShareValue]:
        """Get the last share of a year.

        Args:
            values (List[ShareValue]): The shares, oldest first.
            year (int): The year.

        Returns:
            Optional[ShareValue]: Its last share, `None` when the year has none.
        """
        self.logger.debug("Get the last share of a year (values=%d, year=%s).", len(values), year)
        return next((value for value in reversed(values) if value.period.year == year), None)

    def _total(self, first: List[ShareValue], second: List[ShareValue]) -> List[tuple[date, float]]:
        """Add two shares where both are known.

        Args:
            first (List[ShareValue]): The first shares.
            second (List[ShareValue]): The second shares.

        Returns:
            List[tuple[date, float]]: Their sum per period, oldest first.
        """
        self.logger.debug("Add two shares where both are known (first=%d, second=%d).", len(first), len(second))
        others: Dict[date, float] = {value.period: value.value for value in second}
        return [(value.period, value.value + others[value.period]) for value in first if value.period in others]

    ############################
    # Publicly Exposed Methods #
    ############################

    async def run(self, claim: ClaimSpec) -> ClaimResult:
        """Test the claim: supported when AWS lost at least half the share the paper reports over the same years.

        Args:
            claim (ClaimSpec): The claim, with `start_year`, `end_year` and `paper_drop` (points).

        Returns:
            ClaimResult: What the Synergy shares say of it.

        Raises:
            DatabaseError: If the shares cannot be read.
            KeyError: If `claims.yaml` misses a parameter.
        """
        self.logger.info(
            "Test the claim: supported when AWS lost at least half the share the paper reports over the same years."
        )
        first_year, last_year = int(claim.parameter("start_year")), int(claim.parameter("end_year"))
        paper_drop = claim.parameter("paper_drop")
        amazon = await self.shares.values(self.WORLD, SynergyLabel.AMAZON)
        microsoft = await self.shares.values(self.WORLD, SynergyLabel.MICROSOFT)
        method = f"AWS's world share of cloud infrastructure at the end of {first_year} and {last_year} (Synergy)."
        start, end = self._year_end(amazon, first_year), self._year_end(amazon, last_year)
        if start is None or end is None:
            return self._result(claim, Verdict.NOT_TESTABLE, "No Synergy share of AWS for those years.", "", method)
        drop, latest = start.value - end.value, amazon[-1]
        if drop >= paper_drop / 2:
            verdict = Verdict.SUPPORTED
        elif drop > 0:
            verdict = Verdict.PARTLY_SUPPORTED
        else:
            verdict = Verdict.CONTRADICTED
        total = [point for point in self._total(amazon, microsoft) if point[0].year >= first_year]
        microsoft_start = self._year_end(microsoft, first_year)
        finding = (
            f"From {first_year} to {last_year} Synergy shows AWS losing {drop:.1f} points, against "
            f"{paper_drop:.1f} in the paper's Gartner figures; it stands at {latest.value:.0f}% in "
            f"{latest.period.year}."
        )
        if microsoft_start is not None and total:
            finding += (
                f" Microsoft went from {microsoft_start.value:.0f}% to {microsoft[-1].value:.0f}% over the same "
                f"time, so AWS and Microsoft together moved from {total[0][1]:.0f}% to {total[-1][1]:.0f}%."
            )
        return self._result(
            claim,
            verdict,
            f"AWS {start.value:.1f}% → {end.value:.1f}% ({first_year}-{last_year}), {latest.value:.0f}% in "
            f"{latest.period.year}",
            finding,
            method,
            caveats=[
                "Gartner measures IaaS only; Synergy covers IaaS, PaaS and hosted private cloud.",
                "Some early quarters are estimates read from Synergy's charts.",
            ],
            sources=["Synergy Research Group, world cloud infrastructure shares by quarter (market_shares)"],
            chart_title="World share of cloud infrastructure revenue",
            unit="%",
            series=[
                EvidenceSeries(label="AWS", provider=PaperProvider.AWS, points=[(v.period, v.value) for v in amazon]),
                EvidenceSeries(
                    label="Microsoft", provider=PaperProvider.AZURE, points=[(v.period, v.value) for v in microsoft]
                ),
                EvidenceSeries(label="AWS + Microsoft", points=total, dashed=True),
            ],
        )
