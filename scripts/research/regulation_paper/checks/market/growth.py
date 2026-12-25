from __future__ import annotations

# Standard Library Imports.
from logging import Logger
from typing import Dict, List, Optional, Tuple

# Third Party Imports.
from scipy.stats import spearmanr

# First Party Imports.
from scripts.research.regulation_paper.checks.claim import ClaimCheck
from scripts.research.regulation_paper.checks.quarter_clock import QuarterClock
from scripts.research.regulation_paper.db.database import Database
from scripts.research.regulation_paper.models.enums import ProviderMetric, Verdict
from scripts.research.regulation_paper.models.paper.claim_spec import ClaimSpec
from scripts.research.regulation_paper.models.paper.spec import PaperSpec
from scripts.research.regulation_paper.models.providers.provider_directory import ProviderDirectory
from scripts.research.regulation_paper.models.result.claim_result import ClaimResult
from scripts.research.regulation_paper.models.result.evidence_bar import EvidenceBar


class GrowthCheck(ClaimCheck):
    """Test whether a provider's size holds its growth back (cloud revenue, worldwide).

    Attributes:
        clock (QuarterClock): Counts in quarters.

    Notes:
        The size of a provider is its revenue over the four quarters of the start year, its growth the compound annual
        growth to the latest four quarters that enough providers report. The rank correlation of the two says whether
        the large providers grow faster.
    """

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
        self.clock = QuarterClock(self.logger)

    ############################
    # Internal Helpers Methods #
    ############################

    async def _revenue(self) -> Dict[str, Dict[int, float]]:
        """Read the quarterly cloud revenue of every provider.

        Returns:
            Dict[str, Dict[int, float]]: The revenue, in billions of US dollars, by numbered quarter.

        Raises:
            DatabaseError: If the measures cannot be read.
        """
        self.logger.debug("Read the quarterly cloud revenue of every provider.")
        revenue: Dict[str, Dict[int, float]] = {}
        for value in await self.market.metrics(ProviderMetric.CLOUD_REVENUE):
            index = self.clock.index(value.period)
            if index is not None:
                revenue.setdefault(value.provider, {}).setdefault(index, value.value)
        return revenue

    def _window(self, revenue: Dict[str, Dict[int, float]], first: int, least: int) -> Tuple[Optional[int], List[str]]:
        """Find the latest four quarters that enough providers report, with their full start year.

        Args:
            revenue (Dict[str, Dict[int, float]]): The revenue by provider and numbered quarter.
            first (int): The first quarter of the start year.
            least (int): The fewest providers compared.

        Returns:
            Tuple[Optional[int], List[str]]: The last quarter of the window and the providers compared,
                `None` and no provider when no window has enough.
        """
        self.logger.debug(
            "Find the latest four quarters that enough providers report, with their full start year (revenue=%d, "
            "first=%s, least=%s).",
            len(revenue),
            first,
            least,
        )
        starting = [p for p, quarters in revenue.items() if all(first + k in quarters for k in range(4))]
        latest = max((max(revenue[p]) for p in starting), default=first)
        for end in range(latest, first + 7, -1):
            reporting = [p for p in starting if all(end - k in revenue[p] for k in range(4))]
            if len(reporting) >= least:
                return end, reporting
        return None, []

    ############################
    # Publicly Exposed Methods #
    ############################

    async def run(self, claim: ClaimSpec) -> ClaimResult:
        """Test the claim: partly supported when the large providers do not grow faster (worldwide only).

        Args:
            claim (ClaimSpec): The claim, with `start_year` and `min_providers`.

        Returns:
            ClaimResult: What the cloud revenue says of it.

        Raises:
            DatabaseError: If the measures cannot be read.
            KeyError: If `claims.yaml` misses a parameter.
        """
        self.logger.info(
            "Test the claim: partly supported when the large providers do not grow faster (worldwide only)."
        )
        first = int(claim.parameter("start_year")) * 4
        revenue = await self._revenue()
        end, providers = self._window(revenue, first, int(claim.parameter("min_providers")))
        method = "Spearman rank correlation between each provider's start-year revenue and its compound annual growth."
        if end is None or len(providers) < 3:
            return self._result(
                claim, Verdict.NOT_TESTABLE, "Too few providers report their cloud revenue.", "", method
            )
        years = (end - (first + 3)) / 4
        sizes = [sum(revenue[p][first + k] for k in range(4)) for p in providers]
        growth = [
            ((sum(revenue[p][end - k] for k in range(4)) / size) ** (1 / years) - 1) * 100
            for p, size in zip(providers, sizes, strict=True)
        ]
        test = spearmanr(sizes, growth)
        rho, p_value = float(test[0]), float(test[1])
        if rho <= 0:
            verdict = Verdict.PARTLY_SUPPORTED
        elif p_value >= 0.1:
            verdict = Verdict.NOT_CONFIRMED
        else:
            verdict = Verdict.CONTRADICTED
        window = f"{first // 4} → {self.clock.label(end - 3)}-{self.clock.label(end)}"
        ranked = sorted(zip(providers, sizes, growth, strict=True), key=lambda row: row[2], reverse=True)
        fastest, slowest = ranked[0], ranked[-1]
        finding = (
            f"Across {len(providers)} providers ({window}), the rank correlation between size and growth is "
            f"{rho:+.2f} (p = {p_value:.2f}): "
            + ("the smaller providers grow as fast or faster. " if rho <= 0 else "the larger providers grow faster. ")
            + f"{self._name(fastest[0])} grows fastest ({fastest[2]:.0f}% a year), "
            f"{self._name(slowest[0])} slowest ({slowest[2]:.0f}%)."
        )
        return self._result(
            claim,
            verdict,
            f"Rank correlation size-growth {rho:+.2f} (p = {p_value:.2f}, {len(providers)} providers, worldwide)",
            finding,
            method,
            caveats=[
                "Worldwide revenue: the paper's claim is about the EU, which the project does not hold per provider.",
                f"Only {len(providers)} providers publish their cloud revenue; the paper's IDC panel holds many more, "
                "so a correlation this small in sample is weak evidence either way.",
                "Each provider defines its cloud segment its own way (Microsoft Intelligent Cloud, Google Cloud…).",
            ],
            sources=["Cloud revenue per quarter from annual and quarterly reports (provider_metrics, cloud-revenue)"],
            chart_title=f"Compound annual growth of cloud revenue, {window}",
            unit="% a year",
            bars=[
                EvidenceBar(
                    label=self._name(provider), value=rate, provider=provider, note=f"${size:.1f}bn in {first // 4}"
                )
                for provider, size, rate in ranked
            ],
        )
