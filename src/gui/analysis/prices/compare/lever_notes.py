from __future__ import annotations

# Standard Library Imports.
import html
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Tuple

# First Party Imports.
from gui.theme import Theme
from models.cloud.enums import CloudProvider
from models.pricing.compare.result import CompareResult
from models.pricing.enums import FinOpsLever, IndicatorTone, LeverStatus
from models.pricing.finops.lever_coverage import LeverCoverage
from models.pricing.help.pricing_help import PricingHelp
from models.pricing.optimise.configuration import Configuration


class LeverNotes:
    """Write what the FinOps levers did, readable: a matrix of the providers and the levers, and a section a provider.

    Attributes:
        GLYPHS (ClassVar[Dict[LeverStatus, str]]): The glyph of each status.
        WORDS (ClassVar[Dict[LeverStatus, str]]): What each status means, for people.
        theme (Theme): The application theme (the colours of the statuses).
        help (PricingHelp): The titles of the levers.
        logger (Logger): The notes logger.

    Notes:
        - A `missing` lever is printed first in the warning colour: the provider has no price for it, its cost may
          be overstated. What is available is printed as such, so that what the simulation rests on is visible.
    """

    GLYPHS: ClassVar[Dict[LeverStatus, str]] = {
        LeverStatus.USED: "✅",
        LeverStatus.AVAILABLE: "🟦",
        LeverStatus.MISSING: "⚠️",
        LeverStatus.NOT_APPLICABLE: "·",
        LeverStatus.OFF: "⭘",
    }
    WORDS: ClassVar[Dict[LeverStatus, str]] = {
        LeverStatus.USED: "used: it lowers the best configuration",
        LeverStatus.AVAILABLE: "available: priced, not cheaper for this use case",
        LeverStatus.MISSING: "missing data: not priced at the provider, its cost may be overstated",
        LeverStatus.NOT_APPLICABLE: "not applicable: no item may use it",
        LeverStatus.OFF: "off: not asked for",
    }

    def __init__(self, theme: Theme, help_texts: PricingHelp, logger: Optional[Logger] = None) -> None:
        """Initialize the notes.

        Args:
            theme (Theme): The application theme.
            help_texts (PricingHelp): The titles of the levers.
            logger (Optional[Logger]): The notes logger.
        """
        self.theme, self.help = theme, help_texts
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Internal Helpers Methods #
    ############################

    def _title(self, lever: FinOpsLever) -> str:
        """Get the title of a lever.

        Args:
            lever (FinOpsLever): The lever.

        Returns:
            str: Its title in the help, its key without.
        """
        return self.help.title("controls", f"lever-{lever.value}") or lever.value

    def _color(self, status: LeverStatus) -> str:
        """Get the colour of a status.

        Args:
            status (LeverStatus): The status.

        Returns:
            str: Green used, the warning colour missing, the text available, muted otherwise.
        """
        match status:
            case LeverStatus.USED:
                return self.theme.TONE_COLORS[IndicatorTone.GOOD]
            case LeverStatus.MISSING:
                return self.theme.WARNING
            case LeverStatus.AVAILABLE:
                return self.theme.TEXT
            case _:
                return self.theme.TEXT_MUTED

    def _cell(self, entry: Optional[LeverCoverage]) -> str:
        """Write a cell of the matrix.

        Args:
            entry (Optional[LeverCoverage]): What the lever did at the provider, `None` when unknown.

        Returns:
            str: Its glyph, and the saving of a lever used.
        """
        if entry is None:
            return "<td align='center'>·</td>"
        saved = f"<br><b>-{entry.saved_usd:,.0f}</b>" if entry.status == LeverStatus.USED else ""
        color = self._color(entry.status)
        return f"<td align='center' style='color:{color}'>{self.GLYPHS[entry.status]}{saved}</td>"

    def _legend(self) -> str:
        """Write the legend of the statuses.

        Returns:
            str: One line, a glyph and its meaning per status.
        """
        return " · ".join(
            f"<span style='color:{self._color(status)}'>{glyph} {html.escape(self.WORDS[status])}</span>"
            for status, glyph in self.GLYPHS.items()
        )

    ############################
    # Publicly Exposed Methods #
    ############################

    def matrix(self, result: CompareResult, bests: List[Configuration]) -> str:
        """Write the matrix of the providers and the levers.

        Args:
            result (CompareResult): The optimisation (its coverage).
            bests (List[Configuration]): The best configuration of each provider, cheapest first.

        Returns:
            str: A table: a row a provider (its best, its baseline and what the levers saved), a column a lever.
        """
        coverage: Dict[Tuple[CloudProvider, FinOpsLever], LeverCoverage] = {
            (entry.provider, entry.lever): entry for entry in result.coverage
        }
        head = "".join(f"<th>{html.escape(self._title(lever))}</th>" for lever in FinOpsLever)
        rows = ""
        for best in bests:
            baseline = best.baseline()
            saved = f"{baseline - best.total_usd:,.2f}" if baseline is not None else "?"
            cells = "".join(self._cell(coverage.get((best.provider, lever))) for lever in FinOpsLever)
            name = self.theme.PROVIDER_LABELS.get(best.provider, best.provider.value)
            rows += (
                f"<tr><td><b>{html.escape(name)}</b></td><td align='right'>{best.total_usd:,.2f}</td>"
                f"<td align='right'>{f'{baseline:,.2f}' if baseline is not None else '?'}</td>"
                f"<td align='right'>{saved}</td>{cells}</tr>"
            )
        missing = sum(1 for entry in result.coverage if entry.status == LeverStatus.MISSING)
        warning = (
            f"<p style='color:{self.theme.WARNING}'>⚠️ {missing} levers lack the data to be priced: those providers "
            "may be cheaper than shown (see each provider's tab).</p>"
            if missing
            else ""
        )
        self.logger.debug("Lever matrix: %d providers, %d levers missing data.", len(bests), missing)
        return (
            "<p><b>FinOps levers</b>: what each lever saved on the best configuration of each provider, against its "
            "baseline (list prices, on demand, always on, no lever).</p>"
            f"{warning}<table cellspacing='0' cellpadding='4'><tr><th align='left'>Provider</th><th>Best $</th>"
            f"<th>Baseline $</th><th>Saved $</th>{head}</tr>{rows}</table><p>{self._legend()}</p>"
        )

    def provider(self, result: CompareResult, best: Configuration) -> str:
        """Write what the levers did at a provider.

        Args:
            result (CompareResult): The optimisation (its coverage).
            best (Configuration): The provider's best configuration.

        Returns:
            str: The saving of each lever used, then each lever's status and why, missing data first.
        """
        entries = [entry for entry in result.coverage if entry.provider == best.provider]
        order = list(LeverStatus)
        entries.sort(key=lambda entry: (entry.status != LeverStatus.MISSING, order.index(entry.status)))
        lines = "".join(
            f"<li style='color:{self._color(entry.status)}'>{self.GLYPHS[entry.status]} "
            f"<b>{html.escape(self._title(entry.lever))}</b>: {html.escape(self.WORDS[entry.status])}"
            f"{' — ' + html.escape(entry.detail) if entry.detail else ''}</li>"
            for entry in entries
        )
        baseline = best.baseline()
        head = (
            f"<p><b>Baseline</b> (no lever): {baseline:,.2f} · <b>best</b>: {best.total_usd:,.2f} · "
            f"<b>saved</b>: {baseline - best.total_usd:,.2f} {html.escape(result.unit)}</p>"
            if baseline is not None
            else "<p>The baseline is unknown: an item has no offer without lever.</p>"
        )
        return f"<p><b>FinOps levers</b></p>{head}<ul>{lines}</ul>"
