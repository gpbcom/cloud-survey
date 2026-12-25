from __future__ import annotations

# Standard Library Imports.
from abc import ABC, abstractmethod
from logging import Logger, getLogger
from typing import List, Optional, Sequence

# First Party Imports.
from scripts.research.regulation_paper.db.database import Database
from scripts.research.regulation_paper.db.readers.market_reader import MarketReader
from scripts.research.regulation_paper.models.enums import PolicyEvent, Verdict
from scripts.research.regulation_paper.models.paper.claim_spec import ClaimSpec
from scripts.research.regulation_paper.models.paper.event_marker import EventMarker
from scripts.research.regulation_paper.models.paper.spec import PaperSpec
from scripts.research.regulation_paper.models.providers.provider_directory import ProviderDirectory
from scripts.research.regulation_paper.models.result.claim_result import ClaimResult
from scripts.research.regulation_paper.models.result.evidence_bar import EvidenceBar
from scripts.research.regulation_paper.models.result.evidence_series import EvidenceSeries


class ClaimCheck(ABC):
    """Test a claim of the paper on the cloud-survey database.

    Attributes:
        database (Database): The open database.
        paper (PaperSpec): The paper, its claims and its dated events.
        providers (ProviderDirectory): The display name and colour of each provider.
        market (MarketReader): Reads the market shares and the provider measures.
        logger (Logger): The check logger.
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
        self.logger = logger if logger else getLogger(__name__)
        self.database = database
        self.paper = paper
        self.providers = providers
        self.market = MarketReader(database, self.logger)

    ############################
    # Internal Helpers Methods #
    ############################

    def _name(self, provider: str) -> str:
        """Name a provider as the charts and the findings do.

        Args:
            provider (str): The provider's identifier.

        Returns:
            str: Its display name, else its identifier.
        """
        self.logger.debug("Name a provider as the charts and the findings do (provider=%s).", provider)
        return self.providers.name(provider)

    def _unpriced(self, concepts: Sequence[str]) -> List[str]:
        """Write the caveat naming the services no provider prices, if any.

        Args:
            concepts (Sequence[str]): The service concepts of the use cases that no provider prices.

        Returns:
            List[str]: The caveat, or nothing when every service is priced somewhere.
        """
        self.logger.debug(
            "Write the caveat naming the services no provider prices, if any (concepts=%d).", len(concepts)
        )
        if not concepts:
            return []
        return [
            "Left out of every bill (priced by no provider, or optional and not priced by every provider "
            f"compared): {', '.join(concepts)}."
        ]

    def _events(self, *events: PolicyEvent) -> List[EventMarker]:
        """Get the dated events drawn on a chart.

        Args:
            *events (PolicyEvent): The events, in any order.

        Returns:
            List[EventMarker]: Those `claims.yaml` dates, oldest first.
        """
        self.logger.debug("Get the dated events drawn on a chart (events=%d).", len(events))
        markers = [self.paper.event(event) for event in events]
        return sorted((marker for marker in markers if marker is not None), key=lambda marker: marker.day)

    def _result(
        self,
        claim: ClaimSpec,
        verdict: Verdict,
        observed: str,
        finding: str,
        method: str,
        caveats: Sequence[str] = (),
        sources: Sequence[str] = (),
        chart_title: str = "",
        unit: str = "",
        series: Sequence[EvidenceSeries] = (),
        bars: Sequence[EvidenceBar] = (),
        events: Sequence[EventMarker] = (),
        reference: Optional[float] = None,
        reference_label: str = "",
    ) -> ClaimResult:
        """Write the result of a claim.

        Args:
            claim (ClaimSpec): The claim tested.
            verdict (Verdict): What the data says.
            observed (str): The figure the data gives.
            finding (str): The conclusion.
            method (str): How the claim was tested.
            caveats (Sequence[str]): What limits the verdict.
            sources (Sequence[str]): The data read.
            chart_title (str): The title of the chart.
            unit (str): The unit of the chart's values.
            series (Sequence[EvidenceSeries]): The dated series of a line chart.
            bars (Sequence[EvidenceBar]): The bars of a bar chart.
            events (Sequence[EventMarker]): The events drawn on a line chart.
            reference (Optional[float]): A reference value drawn dashed.
            reference_label (str): The label of the reference.

        Returns:
            ClaimResult: The result, with the claim's missing data and where to find it.
        """
        self.logger.debug(
            "Write the result of a claim (verdict=%s, observed=%s, finding=%s, method=%s, caveats=%d, sources=%d, "
            "chart_title=%s, unit=%s, series=%d, bars=%d, events=%d, reference=%s, reference_label=%s).",
            verdict,
            observed,
            finding,
            method,
            len(caveats),
            len(sources),
            chart_title,
            unit,
            len(series),
            len(bars),
            len(events),
            reference,
            reference_label,
        )
        return ClaimResult(
            key=claim.key,
            title=claim.title,
            statement=claim.statement,
            paper_value=claim.paper_value,
            paper_source=claim.paper_source,
            verdict=verdict,
            observed=observed,
            finding=finding,
            method=method,
            caveats=list(caveats),
            sources=list(sources),
            missing=claim.missing,
            where=list(claim.where),
            chart_title=chart_title,
            unit=unit,
            series=list(series),
            bars=list(bars),
            events=list(events),
            reference=reference,
            reference_label=reference_label,
        )

    ############################
    # Publicly Exposed Methods #
    ############################

    @abstractmethod
    async def run(self, claim: ClaimSpec) -> ClaimResult:
        """Test the claim.

        Args:
            claim (ClaimSpec): The claim, with the thresholds of its verdict.

        Returns:
            ClaimResult: What the data says of it.

        Raises:
            DatabaseError: If the data cannot be read.
            KeyError: If `claims.yaml` misses a parameter of the check.
        """
        self.logger.info("Test the claim.")
        self.logger.error("%s does not test its claim.", type(self).__name__)
        raise NotImplementedError("Each check tests its own claim.")
