from __future__ import annotations

# Standard Library Imports.
from datetime import date
from logging import Logger, getLogger
from typing import ClassVar, List, Optional

# First Party Imports.
from models.ecosystems.config.ecosystem_config import EcosystemConfig
from models.ecosystems.ecosystem_report import EcosystemReport
from models.ecosystems.enums import EcosystemCard, EcosystemColumn, Precedence
from models.ecosystems.help.ecosystem_help import EcosystemHelp


class EcosystemDocRenderer:
    """Print the generated `ecosystems` blocks of `market-models/10-niche-dynamics-cooperation.md`.

    Attributes:
        START (ClassVar[str]): The opening marker of a block.
        END (ClassVar[str]): The closing marker of a block.
        SCOPE (ClassVar[str]): The block of the configured scope.
        RUN (ClassVar[str]): The block saying when and with what the results were computed.
        MARKETPLACES (ClassVar[str]): The block of the marketplaces (the controls card).
        COMPARED (ClassVar[List[Precedence]]): The precedences where both entries are dated and comparable.
        MISSING (ClassVar[str]): The cell of a value not computed.
        config (EcosystemConfig): The scope of the analysis.
        help (EcosystemHelp): The column titles.
        logger (Logger): The renderer logger.
    """

    START: ClassVar[str] = "<!-- ecosystems:{name}:start -->"
    END: ClassVar[str] = "<!-- ecosystems:{name}:end -->"
    SCOPE: ClassVar[str] = "scope"
    RUN: ClassVar[str] = "run"
    MARKETPLACES: ClassVar[str] = "marketplaces"
    COMPARED: ClassVar[List[Precedence]] = [Precedence.PARTNERS_FIRST, Precedence.SAME_YEAR, Precedence.PLATFORM_FIRST]
    MISSING: ClassVar[str] = "-"

    def __init__(self, config: EcosystemConfig, help_texts: EcosystemHelp, logger: Optional[Logger] = None) -> None:
        """Initialize the renderer.

        Args:
            config (EcosystemConfig): The scope of the analysis.
            help_texts (EcosystemHelp): The column titles.
            logger (Optional[Logger]): The renderer logger.
        """
        self.config = config
        self.help = help_texts
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Internal Helpers Methods #
    ############################

    def _column(self, column: EcosystemColumn) -> str:
        """Title a column.

        Args:
            column (EcosystemColumn): The column.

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

    def _percent(self, part: int, whole: int) -> str:
        """Print a share in percent.

        Args:
            part (int): The part.
            whole (int): The whole.

        Returns:
            str: The share, or the missing mark when the whole is zero.
        """
        return f"{100 * part / whole:.0f} %" if whole else self.MISSING

    def _years(self, report: EcosystemReport) -> List[int]:
        """Get the years of the document tables that were computed.

        Args:
            report (EcosystemReport): The analysis.

        Returns:
            List[int]: The configured years present in the report.
        """
        computed = set(report.years())
        years = [year for year in self.config.doc_years if year in computed]
        if not years:
            self.logger.warning("None of the document years was computed: the yearly tables are empty.")
        return years

    ############################
    # Publicly Exposed Methods #
    ############################

    def scope(self) -> str:
        """Print the configured scope.

        Returns:
            str: The block.
        """
        pairs = ", ".join(
            f"{self.config.label(pair.provider)} → {self.config.label(pair.rival)}" for pair in self.config.pairs
        )
        self.logger.debug(
            "Ecosystem scope printed: %d platforms, %d pairs.", len(self.config.platforms), len(self.config.pairs)
        )
        return "\n".join(
            [
                "- **Listings:** every marketplace listing with a publisher, live or delisted. Publishers are compared "
                "in lower case, punctuation aside, without their trailing legal suffixes "
                f"({len(self.config.legal_suffixes)} configured, such as `inc`, `gmbh`, `ltd`).",
                "- **Dates:** the listing dates published by the marketplaces and the launch dates published by the "
                "providers (`added_from = website`). A marketplace enters the yearly measures once it has "
                f"{self.config.min_publishers} dated publishers. Years from {self.config.first_year}.",
                "- **Partners:** a platform's publishers, its own aside (configured name prefixes).",
                f"- **Leaders:** {', '.join(self.config.label(p) for p in self.config.leaders)}.",
                f"- **Platforms compared:** {', '.join(self.config.label(p) for p in self.config.platforms)}.",
                f"- **Pairs followed:** {pairs}.",
            ]
        )

    def run_stamp(self, report: EcosystemReport, day: date) -> str:
        """Print when and with what the results were computed.

        Args:
            report (EcosystemReport): The analysis.
            day (date): The day of the run.

        Returns:
            str: The block.
        """
        listings = sum(row.listings for row in report.reach)
        dated = sum(row.dated for row in report.reach)
        multihomed = sum(row.publishers for row in report.degrees if row.marketplaces > 1)
        self.logger.debug("Ecosystem run stamp printed for %s: %d live listings.", day.isoformat(), listings)
        return (
            f"Computed on {day.isoformat()} from the development database by `render-ecosystems-doc`: {listings:,} "
            f"live listings ({dated:,} dated) on {len(report.reach)} marketplaces, {report.publishers:,} publishers "
            f"of which {multihomed:,} list on two marketplaces or more, {len(report.precedences):,} platform "
            "categories compared."
        )

    def marketplaces(self, report: EcosystemReport) -> str:
        """Print each marketplace: its publishers, its dates and how many of its publishers list elsewhere.

        Args:
            report (EcosystemReport): The analysis.

        Returns:
            str: The table.
        """
        columns = [
            EcosystemColumn.MARKETPLACE,
            EcosystemColumn.LISTINGS,
            EcosystemColumn.PUBLISHERS,
            EcosystemColumn.DATED,
            EcosystemColumn.FIRST_YEAR,
            EcosystemColumn.MULTIHOMED,
            EcosystemColumn.ON_LEADERS,
        ]
        rows = [
            [
                self.config.label(row.provider),
                f"{row.listings:,}",
                f"{row.publishers:,}",
                self._percent(row.dated, row.listings),
                str(row.first_year) if row.first_year is not None else self.MISSING,
                self._percent(row.multihomed, row.publishers),
                self._percent(row.on_leaders, row.publishers),
            ]
            for row in sorted(report.reach, key=lambda row: -row.publishers)
        ]
        self.logger.debug("Marketplaces table printed: %d marketplaces.", len(rows))
        return self._table([self._column(column) for column in columns], rows)

    def shared(self, report: EcosystemReport) -> str:
        """Print the share of each focus marketplace's publishers also listed on each other one, today.

        Args:
            report (EcosystemReport): The analysis.

        Returns:
            str: The table, read by row.
        """
        names = [provider for provider in self.config.focus if any(row.provider is provider for row in report.reach)]
        rows: List[List[str]] = []
        for provider in names:
            cells = []
            for rival in names:
                found = report.share(provider, rival)
                cells.append(
                    self.MISSING
                    if provider is rival or found is None
                    else self._percent(found.shared, found.publishers)
                )
            rows.append([f"**{self.config.label(provider)}**", *cells])
        headers = [self._column(EcosystemColumn.SHARE), *(self.config.label(provider) for provider in names)]
        self.logger.debug("Shared-publishers table printed: %d focus marketplaces.", len(names))
        return self._table(headers, rows)

    def degree(self, report: EcosystemReport) -> str:
        """Print how many publishers list on one, two or more marketplaces.

        Args:
            report (EcosystemReport): The analysis.

        Returns:
            str: The table.
        """
        rows = [
            [
                str(row.marketplaces),
                f"{row.publishers:,}",
                f"{100 * row.publishers / report.publishers:.1f} %" if report.publishers else self.MISSING,
            ]
            for row in report.degrees
        ]
        headers = [self._column(EcosystemColumn.MARKETPLACES), self._column(EcosystemColumn.PUBLISHERS), "Share"]
        self.logger.debug("Multihoming-degree table printed: %d degrees.", len(rows))
        return self._table(headers, rows)

    def series(self, report: EcosystemReport) -> str:
        """Print the share of the configured pairs, by year of dated listing.

        Args:
            report (EcosystemReport): The analysis.

        Returns:
            str: The table: the share of the row's dated publishers also listed on the rival, and their number.
        """
        years = self._years(report)
        rows: List[List[str]] = []
        for pair in self.config.pairs:
            cells = []
            for year in years:
                found = report.share(pair.provider, pair.rival, year)
                cells.append(
                    f"{self._percent(found.shared, found.publishers)} ({found.shared:,})" if found else self.MISSING
                )
            rows.append([f"{self.config.label(pair.provider)} → {self.config.label(pair.rival)}", *cells])
        self.logger.debug("Yearly shared-publishers table printed: %d pairs, %d years.", len(rows), len(years))
        return self._table(["i → j", *(str(year) for year in years)], rows)

    def precedence(self, report: EcosystemReport) -> str:
        """Print, per platform, how many categories each side entered first.

        Args:
            report (EcosystemReport): The analysis.

        Returns:
            str: The table.
        """
        rows: List[List[str]] = []
        for provider in self.config.platforms:
            counts = report.precedence_counts(provider)
            if not any(counts.values()):
                continue
            compared = sum(counts[kind] for kind in self.COMPARED)
            rows.append(
                [
                    self.config.label(provider),
                    *(str(counts[kind]) for kind in Precedence),
                    self._percent(counts[Precedence.PARTNERS_FIRST], compared),
                ]
            )
        headers = [
            self._column(EcosystemColumn.PLATFORM),
            *(self.help.title("precedence", kind.value) for kind in Precedence),
            self._column(EcosystemColumn.COMPARED),
        ]
        self.logger.debug("Precedence table printed: %d platforms.", len(rows))
        return self._table(headers, rows)

    def encroachment(self, report: EcosystemReport) -> str:
        """Print each platform's launches into its partners' categories, in the document years.

        Args:
            report (EcosystemReport): The analysis.

        Returns:
            str: The table.
        """
        years = set(self._years(report))
        columns = [
            EcosystemColumn.PLATFORM,
            EcosystemColumn.YEAR,
            EcosystemColumn.LAUNCHES,
            EcosystemColumn.INTO_PARTNERS,
            EcosystemColumn.INTO_SHARE,
            EcosystemColumn.HELD,
        ]
        rows = [
            [
                self.config.label(row.provider),
                str(row.year),
                str(row.launches),
                str(row.into_partners),
                f"{100 * row.share:.0f} %",
                f"{100 * row.held:.0f} %",
            ]
            for provider in self.config.platforms
            for row in report.encroachment
            if row.provider is provider and row.year in years
        ]
        self.logger.debug("Encroachment table printed: %d platform years.", len(rows))
        return self._table([self._column(column) for column in columns], rows)

    def card(self, card: EcosystemCard, report: EcosystemReport) -> str:
        """Print the block of a card.

        Args:
            card (EcosystemCard): The card.
            report (EcosystemReport): The analysis.

        Returns:
            str: The block (the marketplaces for the controls).
        """
        self.logger.debug("Printing the block of the %s card.", card.value)
        match card:
            case EcosystemCard.SHARED:
                return self.shared(report)
            case EcosystemCard.DEGREE:
                return self.degree(report)
            case EcosystemCard.SERIES:
                return self.series(report)
            case EcosystemCard.PRECEDENCE:
                return self.precedence(report)
            case EcosystemCard.ENCROACHMENT:
                return self.encroachment(report)
            case _:
                return self.marketplaces(report)

    def block(self, card: EcosystemCard) -> str:
        """Name the block of a card.

        Args:
            card (EcosystemCard): The card.

        Returns:
            str: The block name: the card, `marketplaces` for the controls.
        """
        return self.MARKETPLACES if card is EcosystemCard.CONTROLS else card.value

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
            List[str]: The scope, the run stamp, then one block per card.
        """
        return [self.SCOPE, self.RUN, *(self.block(card) for card in EcosystemCard)]
