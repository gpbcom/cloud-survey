from __future__ import annotations

# Standard Library Imports.
from datetime import date
from logging import Logger, getLogger
from typing import ClassVar, List, Optional

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.niches.config.niche_config import NicheConfig
from models.niches.enums import NicheCard, NicheColumn
from models.niches.help.niche_help import NicheHelp
from models.niches.niche_report import NicheReport


class NicheDocRenderer:
    """Print the generated blocks of the niche-dynamics results in `market-models/10-niche-dynamics-cooperation.md`.

    Attributes:
        START (ClassVar[str]): The opening marker of a block.
        END (ClassVar[str]): The closing marker of a block.
        SCOPE (ClassVar[str]): The block of the configured scope.
        RUN (ClassVar[str]): The block saying when and with what the results were computed.
        COVERAGE (ClassVar[str]): The block of the dated share of each catalogue.
        MISSING (ClassVar[str]): The cell of a value not computed.
        config (NicheConfig): The scope of the analysis.
        help (NicheHelp): The column titles.
        logger (Logger): The renderer logger.
    """

    START: ClassVar[str] = "<!-- niches:{name}:start -->"
    END: ClassVar[str] = "<!-- niches:{name}:end -->"
    SCOPE: ClassVar[str] = "scope"
    RUN: ClassVar[str] = "run"
    COVERAGE: ClassVar[str] = "coverage"
    MISSING: ClassVar[str] = "-"

    def __init__(self, config: NicheConfig, help_texts: NicheHelp, logger: Optional[Logger] = None) -> None:
        """Initialize the renderer.

        Args:
            config (NicheConfig): The scope of the analysis.
            help_texts (NicheHelp): The column titles.
            logger (Optional[Logger]): The renderer logger.
        """
        self.config = config
        self.help = help_texts
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Internal Helpers Methods #
    ############################

    def _column(self, column: NicheColumn) -> str:
        """Title a column.

        Args:
            column (NicheColumn): The column.

        Returns:
            str: Its title.
        """
        return self.help.title("columns", column.value)

    def _table(self, headers: List[str], rows: List[List[str]]) -> str:
        """Print a Markdown table.

        Args:
            headers (List[str]): The column titles.
            rows (List[List[str]]): The cells.

        Returns:
            str: The table.
        """
        lines = [f"| {' | '.join(headers)} |", f"|{'---|' * len(headers)}"]
        lines.extend(f"| {' | '.join(row)} |" for row in rows)
        return "\n".join(lines)

    def _years(self, report: NicheReport) -> List[int]:
        """Get the years of the document tables that were computed.

        Args:
            report (NicheReport): The analysis.

        Returns:
            List[int]: The configured years present in the report.
        """
        computed = set(report.years())
        years = [year for year in self.config.doc_years if year in computed]
        if not years:
            self.logger.warning("None of the document years was computed: the tables are empty.")
        return years

    def _value(self, value: Optional[float], digits: int = 2) -> str:
        """Print a figure.

        Args:
            value (Optional[float]): The figure, `None` when not computed.
            digits (int): The decimals.

        Returns:
            str: The figure, or the missing mark.
        """
        return self.MISSING if value is None else f"{value:.{digits}f}"

    ############################
    # Publicly Exposed Methods #
    ############################

    def scope(self) -> str:
        """Print the configured scope.

        Returns:
            str: The block.
        """
        pairs = ", ".join(
            f"{self.config.label(pair.provider)} ← {self.config.label(pair.rival)}" for pair in self.config.pairs
        )
        self.logger.debug(
            "Niche scope printed: %d excluded domains, %d pairs.",
            len(self.config.excluded_domains),
            len(self.config.pairs),
        )
        return "\n".join(
            [
                f"- **Products:** live and deleted products of every catalogue, each counted once in each of its "
                f"taxonomy domains, except {', '.join(f'`{domain}`' for domain in self.config.excluded_domains)}.",
                "- **Dates:** the launch dates published by the providers' websites (`added_from = website`). A "
                "product is offered in a year when it was launched up to its end and not deleted before.",
                f"- **Threshold:** a provider is compared in a year once it has at least {self.config.min_products} "
                f"dated products. Years from {self.config.first_year}.",
                f"- **Leaders** (market summary): {', '.join(self.config.label(p) for p in self.config.leaders)}.",
                f"- **Pairs followed:** {pairs}.",
            ]
        )

    def run_stamp(self, report: NicheReport, day: date) -> str:
        """Print when and with what the results were computed.

        Args:
            report (NicheReport): The analysis.
            day (date): The day of the run.

        Returns:
            str: The block.
        """
        products = sum(row.products for row in report.coverage)
        dated = sum(row.dated for row in report.coverage)
        years = report.years()
        span = f"{years[0]} to {years[-1]}" if years else "no year"
        self.logger.debug("Niche run stamp printed for %s: %d live products, %s.", day.isoformat(), products, span)
        return (
            f"Computed on {day.isoformat()} from the development database by `render-niches-doc`: {products:,} live "
            f"products ({dated:,} dated) over {report.domains} domains, {span}."
        )

    def coverage(self, report: NicheReport) -> str:
        """Print the dated share of each catalogue.

        Args:
            report (NicheReport): The analysis.

        Returns:
            str: The table.
        """
        headers = [self._column(column) for column in (NicheColumn.PROVIDER, NicheColumn.PRODUCTS, NicheColumn.DATED)]
        headers.append(self._column(NicheColumn.DATED_SHARE))
        rows = [
            [
                self.config.label(row.provider),
                f"{row.products:,}",
                f"{row.dated:,}",
                f"{100 * row.dated / row.products:.0f} %" if row.products else self.MISSING,
            ]
            for row in sorted(report.coverage, key=lambda row: -row.products)
        ]
        self.logger.debug("Coverage table printed: %d catalogues.", len(rows))
        return self._table(headers, rows)

    def breadth(self, report: NicheReport) -> str:
        """Print the breadth of the focus providers in the document years.

        Args:
            report (NicheReport): The analysis.

        Returns:
            str: The table.
        """
        years = self._years(report)
        rows: List[List[str]] = []
        for provider in self.config.focus:
            cells = []
            for year in years:
                found = report.breadth(provider, year)
                cells.append(self._value(found.breadth, 1) if found else self.MISSING)
            rows.append([self.config.label(provider), *cells])
        table = self._table([self._column(NicheColumn.PROVIDER), *(str(year) for year in years)], rows)
        last = years[-1] if years else None
        occupied = [
            f"{self.config.label(provider)} {found.occupied}"
            for provider in self.config.focus
            if last is not None and (found := report.breadth(provider, last)) is not None
        ]
        note = f"\n\n{self.MISSING}: too few dated products that year. Out of {report.domains} domains."
        if occupied:
            note += f" {self._column(NicheColumn.OCCUPIED)} in {last}: {', '.join(occupied)}."
        self.logger.debug("Breadth table printed: %d providers, %d years.", len(rows), len(years))
        return table + note

    def overlap(self, report: NicheReport) -> str:
        """Print the overlap matrix of the focus providers in the last document year.

        Args:
            report (NicheReport): The analysis.

        Returns:
            str: The table: the pressure of the column's provider on the row's.
        """
        years = self._years(report)
        if not years:
            self.logger.warning("No document year was computed: the overlap matrix is not printed.")
            return "No year computed."
        year = years[-1]
        names: List[CloudProvider] = [p for p in self.config.focus if report.breadth(p, year) is not None]
        rows: List[List[str]] = []
        for provider in names:
            cells = []
            for rival in names:
                found = report.overlap(provider, rival, year)
                cells.append("1.00" if provider is rival else self._value(found.alpha if found else None))
            rows.append([f"**{self.config.label(provider)}**", *cells])
        headers = [f"{self._column(NicheColumn.ALPHA)} ({year})", *(self.config.label(provider) for provider in names)]
        self.logger.debug("Overlap matrix of %d printed: %d providers.", year, len(names))
        return self._table(headers, rows)

    def pairs(self, report: NicheReport) -> str:
        """Print the overlap of the configured pairs in the document years.

        Args:
            report (NicheReport): The analysis.

        Returns:
            str: The table.
        """
        years = self._years(report)
        rows: List[List[str]] = []
        for pair in self.config.pairs:
            cells = []
            for year in years:
                found = report.overlap(pair.provider, pair.rival, year)
                cells.append(self._value(found.alpha if found else None))
            rows.append([f"{self.config.label(pair.provider)} ← {self.config.label(pair.rival)}", *cells])
        self.logger.debug("Pairs table printed: %d pairs, %d years.", len(rows), len(years))
        return self._table(["i ← j", *(str(year) for year in years)], rows)

    def market(self, report: NicheReport) -> str:
        """Print the summary of the overlaps in the document years.

        Args:
            report (NicheReport): The analysis.

        Returns:
            str: The table.
        """
        years = set(self._years(report))
        headers = [
            self._column(column)
            for column in (
                NicheColumn.YEAR,
                NicheColumn.PROVIDERS,
                NicheColumn.MEDIAN,
                NicheColumn.P10,
                NicheColumn.P90,
                NicheColumn.LEADERS,
            )
        ]
        rows = [
            [
                str(row.year),
                str(row.providers),
                self._value(row.median),
                self._value(row.p10),
                self._value(row.p90),
                self._value(row.leaders),
            ]
            for row in report.market
            if row.year in years
        ]
        self.logger.debug("Market table printed: %d years.", len(rows))
        return self._table(headers, rows)

    def card(self, card: NicheCard, report: NicheReport) -> str:
        """Print the block of a card.

        Args:
            card (NicheCard): The card (not the controls).
            report (NicheReport): The analysis.

        Returns:
            str: The block.
        """
        self.logger.debug("Printing the block of the %s card.", card.value)
        match card:
            case NicheCard.BREADTH:
                return self.breadth(report)
            case NicheCard.OVERLAP:
                return self.overlap(report)
            case NicheCard.PAIRS:
                return self.pairs(report)
            case NicheCard.MARKET:
                return self.market(report)
            case _:
                return self.coverage(report)

    def splice(self, text: str, name: str, block: str) -> str:
        """Put a generated block between its markers.

        Args:
            text (str): The document.
            name (str): The block name.
            block (str): The block.

        Returns:
            str: The document with the block replaced, unchanged when the markers are missing.
        """
        start, end = self.START.format(name=name), self.END.format(name=name)
        if start not in text or end not in text:
            self.logger.warning("The markers of the %s block are missing: the document is left as is.", name)
            return text
        head, rest = text.split(start, 1)
        _, tail = rest.split(end, 1)
        self.logger.info("The %s block is written (%d characters).", name, len(block))
        return f"{head}{start}\n{block}\n{end}{tail}"

    def names(self) -> List[str]:
        """Get the names of every block.

        Returns:
            List[str]: The scope, the run stamp, the coverage, then one block per result card.
        """
        cards = [card.value for card in NicheCard if card is not NicheCard.CONTROLS]
        return [self.SCOPE, self.RUN, self.COVERAGE, *cards]
