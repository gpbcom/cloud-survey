from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, List, Optional, Tuple

# First Party Imports.
from gui.analysis.cards.matrix_chart import MatrixTexts, MatrixValues
from gui.analysis.compounding.cards.card_format import CardFormat
from gui.analysis.drivers.charts.driver_bar_chart import DriverBar
from models.compounding.compounding_report import CompoundingReport
from models.compounding.enums import CompoundingColumn
from models.compounding.help.compounding_help import CompoundingHelp
from models.compounding.results.fits.estimate import Estimate
from models.compounding.results.scores.summary_row import SummaryRow

type SummaryMatrix = Tuple[List[str], List[str], MatrixValues, MatrixTexts, MatrixTexts]


class CompoundingCharts:
    """Turn a service-compounding report into the data of the charts its tables had none of.

    Attributes:
        ESTIMATES (ClassVar[Tuple[CompoundingColumn, ...]]): The columns of the summary holding an estimate, in their
            order.
        help (CompoundingHelp): The names of the columns and the verdicts.
        format (CardFormat): The writer of the provider names, colours and estimates.
        logger (Logger): The builder logger.

    Notes:
        - The coverage of each provider becomes bars, the summary a matrix of the significant effects: green when an
          estimate's interval is above zero, red when below, grey when it includes zero. Every number stays in the
          tables under the charts.
    """

    ESTIMATES: ClassVar[Tuple[CompoundingColumn, ...]] = (
        CompoundingColumn.HEAPS,
        CompoundingColumn.GROWTH,
        CompoundingColumn.DENSITY,
        CompoundingColumn.FOUNDATIONS,
        CompoundingColumn.EXPERIENCE,
        CompoundingColumn.SIZE,
        CompoundingColumn.SHARE,
        CompoundingColumn.MARKET,
    )

    def __init__(
        self, compounding_help: CompoundingHelp, card_format: CardFormat, logger: Optional[Logger] = None
    ) -> None:
        """Initialize the builder.

        Args:
            compounding_help (CompoundingHelp): The names of the columns and the verdicts.
            card_format (CardFormat): The writer of the provider names, colours and estimates.
            logger (Optional[Logger]): The builder logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.help = compounding_help
        self.format = card_format

    ############################
    # Publicly Exposed Methods #
    ############################

    def estimate(self, row: SummaryRow, column: CompoundingColumn) -> Optional[Estimate]:
        """Get an estimate of a summary row.

        Args:
            row (SummaryRow): The row.
            column (CompoundingColumn): An estimate column.

        Returns:
            Optional[Estimate]: The estimate, `None` when not fitted.
        """
        match column:
            case CompoundingColumn.HEAPS:
                return row.heaps
            case CompoundingColumn.GROWTH:
                return row.growth
            case CompoundingColumn.DENSITY:
                return row.density
            case CompoundingColumn.FOUNDATIONS:
                return row.foundations
            case CompoundingColumn.EXPERIENCE:
                return row.experience
            case CompoundingColumn.SIZE:
                return row.size
            case CompoundingColumn.SHARE:
                return row.share
            case _:
                return row.market

    def coverage_bars(self, report: CompoundingReport) -> List[DriverBar]:
        """Build the bars of the dated products of each provider.

        Args:
            report (CompoundingReport): The analysis.

        Returns:
            List[DriverBar]: The dated products kept per provider, every column of the coverage in the tooltip.
        """
        bars: List[DriverBar] = []
        for row in report.coverage:
            name = self.format.provider(row.provider) + (" (excluded)" if row.excluded else "")
            tooltip = (
                f"{name}: {row.products} dated products, {row.held} held at the start, window {row.first}-{row.last}, "
                f"{row.categories} categories, {row.events} entries, {row.share_years} years with a market share"
            )
            bars.append((name, float(row.products), None, None, self.format.color(row.provider), tooltip, None))
        self.logger.debug("%d coverage bars.", len(bars))
        return bars

    def summary_matrix(self, report: CompoundingReport) -> SummaryMatrix:
        """Build the matrix of the significant effects of each provider.

        Args:
            report (CompoundingReport): The analysis.

        Returns:
            SummaryMatrix: The providers (rows), the estimate columns, the sign of each significant estimate (1, -1,
                0 when its interval includes zero, `None` when not fitted), the text of each cell (the estimate, a
                star when significant) and its tooltip (with its interval and the verdict of the row).
        """
        rows: List[str] = []
        values: MatrixValues = []
        texts: MatrixTexts = []
        tooltips: MatrixTexts = []
        for row in report.summary:
            name = self.format.provider(row.provider) + (" (excluded)" if row.excluded else "")
            verdict = self.help.title("verdicts", row.verdict.value)
            row_values: List[Optional[float]] = []
            row_texts: List[str] = []
            row_tips: List[str] = []
            for column in self.ESTIMATES:
                found = self.estimate(row, column)
                if found is None:
                    row_values.append(None)
                    row_texts.append("-")
                    row_tips.append(f"not fitted, verdict: {verdict}")
                    continue
                significant = found.significant()
                row_values.append((1.0 if found.value > 0 else -1.0) if significant else 0.0)
                row_texts.append(f"{found.value:+.2g}" + (" *" if significant else ""))
                row_tips.append(f"{self.format.estimate(found)}, verdict: {verdict}")
            rows.append(name)
            values.append(row_values)
            texts.append(row_texts)
            tooltips.append(row_tips)
        columns = [self.help.title("columns", column.value) for column in self.ESTIMATES]
        self.logger.debug("Summary matrix: %d rows.", len(rows))
        return rows, columns, values, texts, tooltips
