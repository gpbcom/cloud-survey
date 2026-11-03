from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import Dict, List, Optional, Tuple

# First Party Imports.
from gui.analysis.cards.overview_board import OverviewContent, OverviewFinding, OverviewTile
from gui.analysis.compounding.cards.card_format import CardFormat
from models.cloud.enums import CloudProvider
from models.overview.enums import FindingTone
from models.pricing.enums import PricingCard, PricingFinding
from models.pricing.help.pricing_help import PricingHelp
from models.pricing.pricing_report import PricingReport


class PricingOverview:
    """Write the overview of a price-history run: its headline figures and its findings in plain sentences.

    Attributes:
        help (PricingHelp): The captions and the sentence templates (`overview` group of the help).
        format (CardFormat): The writer of the provider names.
        logger (Logger): The writer logger.

    Notes:
        - Every figure of a sentence is read from the report, never estimated: a finding whose data is missing is left
          out.
        - Each finding links to the view showing its numbers (the key of its card).
    """

    def __init__(self, pricing_help: PricingHelp, card_format: CardFormat, logger: Optional[Logger] = None) -> None:
        """Initialize the writer.

        Args:
            pricing_help (PricingHelp): The captions and the sentence templates.
            card_format (CardFormat): The writer of the provider names.
            logger (Optional[Logger]): The writer logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.help = pricing_help
        self.format = card_format

    ############################
    # Internal Helpers Methods #
    ############################

    def _sentence(self, finding: PricingFinding, values: Dict[str, str]) -> str:
        """Fill the template of a finding.

        Args:
            finding (PricingFinding): The finding.
            values (Dict[str, str]): The value of each placeholder.

        Returns:
            str: The sentence, empty when its template names an unknown placeholder.
        """
        template = self.help.text("overview", finding.value)
        try:
            return template.format_map(values)
        except (KeyError, ValueError) as e:
            self.logger.error("The overview template %s cannot be filled: %s", finding.value, e)
            return ""

    def _tile(self, finding: PricingFinding, value: str) -> OverviewTile:
        """Build a headline figure.

        Args:
            finding (PricingFinding): The figure.
            value (str): Its value.

        Returns:
            OverviewTile: The value, its caption and its explanation.
        """
        return value, self.help.title("overview", finding.value), self.help.text("overview", finding.value)

    def _coverage(self, report: PricingReport) -> Optional[OverviewFinding]:
        """Find the providers publishing the most and the fewest prices.

        Args:
            report (PricingReport): The analysis.

        Returns:
            Optional[OverviewFinding]: The finding, `None` with fewer than two measured providers.
        """
        measured = [row for row in report.providers if row.priced is not None]
        if len(measured) < 2:
            return None
        best = max(measured, key=lambda row: row.priced or 0.0)
        worst = min(measured, key=lambda row: row.priced or 0.0)
        text = self._sentence(
            PricingFinding.COVERAGE,
            {
                "best": self.format.provider(best.provider),
                "best_share": f"{100 * (best.priced or 0.0):.0f} %",
                "worst": self.format.provider(worst.provider),
                "worst_share": f"{100 * (worst.priced or 0.0):.0f} %",
            },
        )
        return text, PricingCard.CONTROLS.value, FindingTone.NEUTRAL

    def _index(self, report: PricingReport) -> Optional[OverviewFinding]:
        """Find the compute index which moved the most over the history.

        Args:
            report (PricingReport): The analysis.

        Returns:
            Optional[OverviewFinding]: The finding, `None` without an index of two months.
        """
        spans: Dict[CloudProvider, List[Tuple[str, float]]] = {}
        for row in sorted(report.index, key=lambda item: item.month):
            spans.setdefault(row.provider, []).append((row.month.isoformat()[:7], row.value))
        moves = [
            (provider, points[0], points[-1], points[-1][1] / points[0][1] - 1)
            for provider, points in spans.items()
            if len(points) > 1 and points[0][1]
        ]
        if not moves:
            return None
        provider, first, last, change = max(moves, key=lambda move: abs(move[3]))
        text = self._sentence(
            PricingFinding.INDEX,
            {
                "provider": self.format.provider(provider),
                "first": f"{first[1]:.0f}",
                "start": first[0],
                "last": f"{last[1]:.0f}",
                "end": last[0],
                "change": f"{100 * change:+.0f} %",
            },
        )
        return text, PricingCard.INDEX.value, FindingTone.POSITIVE if change < 0 else FindingTone.WARNING

    def _changes(self, report: PricingReport) -> Optional[OverviewFinding]:
        """Find the provider which changed the most prices.

        Args:
            report (PricingReport): The analysis.

        Returns:
            Optional[OverviewFinding]: The finding, `None` without a price change.
        """
        totals: Dict[CloudProvider, Tuple[int, int, int, int]] = {}
        for row in report.changes:
            increases, decreases, months, resets = totals.get(row.provider, (0, 0, 0, 0))
            totals[row.provider] = (
                increases + row.increases,
                decreases + row.decreases,
                months + 1,
                resets + (1 if row.reset else 0),
            )
        if not any(increases + decreases for increases, decreases, _, _ in totals.values()):
            return None
        provider, (increases, decreases, months, resets) = max(totals.items(), key=lambda item: item[1][0] + item[1][1])
        text = self._sentence(
            PricingFinding.CHANGES,
            {
                "provider": self.format.provider(provider),
                "decreases": str(decreases),
                "increases": str(increases),
                "months": str(months),
                "resets": str(resets),
            },
        )
        return text, PricingCard.CHANGES.value, FindingTone.NEUTRAL

    def _reactions(self, report: PricingReport) -> Optional[OverviewFinding]:
        """Find the strongest lead-lag link between two providers.

        Args:
            report (PricingReport): The analysis.

        Returns:
            Optional[OverviewFinding]: The finding, `None` without a measured pair.
        """
        measured = [row for row in report.reactions if row.rho is not None]
        if not measured:
            return None
        row = max(measured, key=lambda item: abs(item.rho or 0.0))
        text = self._sentence(
            PricingFinding.REACTIONS,
            {
                "pair": f"{self.format.provider(row.first)} / {self.format.provider(row.second)}",
                "rho": f"{row.rho or 0.0:+.2f}",
                "lag": self.format.number(row.lag, "{:.0f}"),
                "months": str(row.months),
            },
        )
        return text, PricingCard.REACTIONS.value, FindingTone.NEUTRAL

    def _events(self, report: PricingReport) -> Optional[OverviewFinding]:
        """Find the largest egress effect around a Data Act date.

        Args:
            report (PricingReport): The analysis.

        Returns:
            Optional[OverviewFinding]: The finding, `None` without a measured effect.
        """
        measured = [row for row in report.events if row.effect is not None]
        if not measured:
            return None
        row = max(measured, key=lambda item: abs(item.effect or 0.0))
        text = self._sentence(
            PricingFinding.EVENTS,
            {"provider": self.format.provider(row.provider), "event": row.event, "effect": f"{row.effect or 0.0:+.3f}"},
        )
        return text, PricingCard.EVENTS.value, FindingTone.NEUTRAL

    def _backtest(self, report: PricingReport) -> Optional[OverviewFinding]:
        """Count how often the drift forecast beats the naive benchmark.

        Args:
            report (PricingReport): The analysis.

        Returns:
            Optional[OverviewFinding]: The finding, `None` without a back-test.
        """
        ratios = [row.ratio for row in report.backtests if row.ratio is not None]
        if not ratios:
            return None
        better = sum(1 for ratio in ratios if ratio < 1)
        text = self._sentence(PricingFinding.BACKTEST, {"better": str(better), "total": str(len(ratios))})
        tone = FindingTone.POSITIVE if 2 * better > len(ratios) else FindingTone.WARNING
        return text, PricingCard.BACKTEST.value, tone

    ############################
    # Publicly Exposed Methods #
    ############################

    def content(self, report: PricingReport) -> OverviewContent:
        """Write the overview of a run.

        Args:
            report (PricingReport): The analysis.

        Returns:
            OverviewContent: The headline figures and the findings (those whose data is there).
        """
        tiles = [
            self._tile(PricingFinding.PROVIDERS, str(len(report.providers))),
            self._tile(PricingFinding.MONTH, report.month.isoformat()[:7] if report.month else "-"),
            self._tile(PricingFinding.INDEX_MONTHS, str(len(report.index))),
        ]
        found = [
            self._coverage(report),
            self._index(report),
            self._changes(report),
            self._reactions(report),
            self._events(report),
            self._backtest(report),
        ]
        findings = [finding for finding in found if finding is not None and finding[0]]
        if len(findings) < len(found):
            self.logger.warning("%d of %d price findings left out (no data).", len(found) - len(findings), len(found))
        self.logger.info("Price overview written: %d findings.", len(findings))
        return tiles, findings
