from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Tuple

# First Party Imports.
from gui.analysis.cards.overview_board import OverviewContent, OverviewFinding, OverviewTile
from gui.analysis.compounding.cards.card_format import CardFormat
from models.niches.config.niche_config import NicheConfig
from models.niches.enums import NicheCard, NicheFinding
from models.niches.help.niche_help import NicheHelp
from models.niches.niche_report import NicheReport
from models.overview.enums import FindingTone


class NichesOverview:
    """Write the overview of a niche-dynamics run: its headline figures and its findings in plain sentences.

    Attributes:
        HALF_DATED (ClassVar[float]): The dated share below which the least dated catalogue is a warning.
        help (NicheHelp): The captions and the sentence templates (`overview` group of the help).
        format (CardFormat): The writer of the provider names.
        logger (Logger): The writer logger.

    Notes:
        - Every figure of a sentence is read from the report,
          never estimated: a finding whose data is missing is left out.
        - Each finding links to the view showing its numbers (the key of its card).
    """

    HALF_DATED: ClassVar[float] = 0.5

    def __init__(self, niche_help: NicheHelp, card_format: CardFormat, logger: Optional[Logger] = None) -> None:
        """Initialize the writer.

        Args:
            niche_help (NicheHelp): The captions and the sentence templates.
            card_format (CardFormat): The writer of the provider names.
            logger (Optional[Logger]): The writer logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.help = niche_help
        self.format = card_format

    ############################
    # Internal Helpers Methods #
    ############################

    def _sentence(self, finding: NicheFinding, values: Dict[str, str]) -> str:
        """Fill the template of a finding.

        Args:
            finding (NicheFinding): The finding.
            values (Dict[str, str]): The value of each placeholder.

        Returns:
            str: The sentence, empty when its template names an unknown placeholder.
        """
        try:
            return self.help.text("overview", finding.value).format_map(values)
        except (KeyError, ValueError) as e:
            self.logger.error("The overview template %s cannot be filled: %s", finding.value, e)
            return ""

    def _tile(self, finding: NicheFinding, value: str) -> OverviewTile:
        """Build a headline figure.

        Args:
            finding (NicheFinding): The figure.
            value (str): Its value.

        Returns:
            OverviewTile: The value, its caption and its explanation.
        """
        return value, self.help.title("overview", finding.value), self.help.text("overview", finding.value)

    def _coverage(self, report: NicheReport) -> Optional[OverviewFinding]:
        """Find the least dated catalogue.

        Args:
            report (NicheReport): The analysis.

        Returns:
            Optional[OverviewFinding]: The finding, `None` without a catalogue.
        """
        measured = [row for row in report.coverage if row.products]
        if not measured:
            return None
        row = min(measured, key=lambda item: item.dated / item.products)
        share = row.dated / row.products
        text = self._sentence(
            NicheFinding.COVERAGE,
            {
                "provider": self.format.provider(row.provider),
                "share": f"{100 * share:.0f} %",
                "products": str(row.products),
            },
        )
        return text, NicheCard.CONTROLS.value, FindingTone.WARNING if share < self.HALF_DATED else FindingTone.NEUTRAL

    def _breadth(self, report: NicheReport, config: NicheConfig) -> Optional[OverviewFinding]:
        """Find the broadest and the narrowest niches of the focus providers in the latest year.

        Args:
            report (NicheReport): The analysis.
            config (NicheConfig): The scope of the analysis (its focus providers).

        Returns:
            Optional[OverviewFinding]: The finding, `None` with fewer than two measured focus providers.
        """
        years = report.years()
        if not years:
            return None
        year = years[-1]
        found = [row for provider in config.focus if (row := report.breadth(provider, year)) is not None]
        if len(found) < 2:
            return None
        broadest = max(found, key=lambda row: row.breadth)
        narrowest = min(found, key=lambda row: row.breadth)
        text = self._sentence(
            NicheFinding.BREADTH,
            {
                "year": str(year),
                "broadest": self.format.provider(broadest.provider),
                "broad": f"{broadest.breadth:.1f}",
                "narrowest": self.format.provider(narrowest.provider),
                "narrow": f"{narrowest.breadth:.1f}",
            },
        )
        return text, NicheCard.BREADTH.value, FindingTone.NEUTRAL

    def _overlap(self, report: NicheReport) -> Optional[OverviewFinding]:
        """Find the strongest overlap of the latest year.

        Args:
            report (NicheReport): The analysis.

        Returns:
            Optional[OverviewFinding]: The finding, `None` without an overlap.
        """
        years = report.years()
        if not years:
            return None
        found = [row for row in report.overlaps if row.year == years[-1] and row.provider is not row.rival]
        if not found:
            return None
        row = max(found, key=lambda item: item.alpha)
        text = self._sentence(
            NicheFinding.OVERLAP,
            {
                "year": str(row.year),
                "rival": self.format.provider(row.rival),
                "provider": self.format.provider(row.provider),
                "alpha": f"{row.alpha:.2f}",
            },
        )
        return text, NicheCard.OVERLAP.value, FindingTone.NEUTRAL

    def _pairs(self, report: NicheReport, config: NicheConfig) -> Optional[OverviewFinding]:
        """Find the configured pair whose overlap moved the most.

        Args:
            report (NicheReport): The analysis.
            config (NicheConfig): The scope of the analysis (its pairs).

        Returns:
            Optional[OverviewFinding]: The finding, `None` without a pair measured over two years.
        """
        moves: List[Tuple[str, Tuple[int, float], Tuple[int, float]]] = []
        for pair in config.pairs:
            points = sorted(
                (row.year, row.alpha)
                for row in report.overlaps
                if row.provider is pair.provider and row.rival is pair.rival
            )
            if len(points) > 1:
                label = f"{self.format.provider(pair.provider)} ← {self.format.provider(pair.rival)}"
                moves.append((label, points[0], points[-1]))
        if not moves:
            return None
        label, first, last = max(moves, key=lambda move: abs(move[2][1] - move[1][1]))
        text = self._sentence(
            NicheFinding.PAIRS,
            {
                "pair": label,
                "first": f"{first[1]:.2f}",
                "start": str(first[0]),
                "last": f"{last[1]:.2f}",
                "end": str(last[0]),
            },
        )
        return text, NicheCard.PAIRS.value, FindingTone.NEUTRAL

    def _market(self, report: NicheReport) -> Optional[OverviewFinding]:
        """Find how the median overlap moved over the years.

        Args:
            report (NicheReport): The analysis.

        Returns:
            Optional[OverviewFinding]: The finding, `None` with fewer than two years.
        """
        rows = sorted(report.market, key=lambda row: row.year)
        if len(rows) < 2:
            return None
        first, last = rows[0], rows[-1]
        text = self._sentence(
            NicheFinding.MARKET,
            {
                "first": f"{first.median:.2f}",
                "start": str(first.year),
                "last": f"{last.median:.2f}",
                "end": str(last.year),
                "p10": f"{last.p10:.2f}",
                "p90": f"{last.p90:.2f}",
            },
        )
        return text, NicheCard.MARKET.value, FindingTone.NEUTRAL

    ############################
    # Publicly Exposed Methods #
    ############################

    def content(self, report: NicheReport, config: NicheConfig) -> OverviewContent:
        """Write the overview of a run.

        Args:
            report (NicheReport): The analysis.
            config (NicheConfig): The scope of the analysis.

        Returns:
            OverviewContent: The headline figures and the findings (those whose data is there).
        """
        tiles = [
            self._tile(NicheFinding.CATALOGUES, str(len(report.coverage))),
            self._tile(NicheFinding.YEARS, str(len(report.years()))),
            self._tile(NicheFinding.DOMAINS, str(report.domains)),
            self._tile(NicheFinding.OVERLAPS, str(len(report.overlaps))),
        ]
        found = [
            self._breadth(report, config),
            self._overlap(report),
            self._pairs(report, config),
            self._market(report),
            self._coverage(report),
        ]
        findings = [finding for finding in found if finding is not None and finding[0]]
        if len(findings) < len(found):
            self.logger.warning("%d of %d niche findings left out (no data).", len(found) - len(findings), len(found))
        self.logger.info("Niche overview written: %d findings.", len(findings))
        return tiles, findings
