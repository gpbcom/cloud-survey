from __future__ import annotations

# Standard Library Imports.
from datetime import date
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Tuple

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.pricing.config.pricing_config import PricingConfig
from models.pricing.enums import PricingCard, PricingColumn
from models.pricing.help.pricing_help import PricingHelp
from models.pricing.pricing_report import PricingReport


class PricingDocRenderer:
    """Print the generated blocks of the price indicators and dynamics in `docs/analysis/price-history.md`.

    Attributes:
        START (ClassVar[str]): The opening marker of a block.
        END (ClassVar[str]): The closing marker of a block.
        SCOPE (ClassVar[str]): The block of the configured scope.
        RUN (ClassVar[str]): The block saying when the results were computed.
        PROVIDERS (ClassVar[str]): The block of the provider indicators (the controls card).
        MISSING (ClassVar[str]): The cell of a value not computed.
        config (PricingConfig): The scope of the analysis.
        help (PricingHelp): The column titles.
        logger (Logger): The renderer logger.
    """

    START: ClassVar[str] = "<!-- pricing:{name}:start -->"
    END: ClassVar[str] = "<!-- pricing:{name}:end -->"
    SCOPE: ClassVar[str] = "scope"
    RUN: ClassVar[str] = "run"
    PROVIDERS: ClassVar[str] = "providers"
    GLOSSARY: ClassVar[str] = "glossary"
    MISSING: ClassVar[str] = "-"

    def __init__(self, config: PricingConfig, help_texts: PricingHelp, logger: Optional[Logger] = None) -> None:
        """Initialize the renderer.

        Args:
            config (PricingConfig): The scope of the analysis.
            help_texts (PricingHelp): The column titles.
            logger (Optional[Logger]): The renderer logger.
        """
        self.config = config
        self.help = help_texts
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Internal Helpers Methods #
    ############################

    def _titles(self, *columns: PricingColumn) -> List[str]:
        """Title columns.

        Args:
            *columns (PricingColumn): The columns.

        Returns:
            List[str]: Their titles.
        """
        return [self.help.title("columns", column.value) for column in columns]

    def _table(self, headers: List[str], rows: List[List[str]]) -> str:
        """Print a Markdown table.

        Args:
            headers (List[str]): The column titles.
            rows (List[List[str]]): The cells.

        Returns:
            str: The table, or a sentence when it has no row.
        """
        if not rows:
            self.logger.warning("A table of %d columns has no row: nothing measured is printed.", len(headers))
            return "Nothing measured yet."
        self.logger.debug("Table of %d columns and %d rows printed.", len(headers), len(rows))
        lines = [f"| {' | '.join(headers)} |", f"|{'---|' * len(headers)}"]
        lines.extend(f"| {' | '.join(row)} |" for row in rows)
        return "\n".join(lines)

    def _number(self, value: Optional[float], digits: int = 3) -> str:
        """Print a figure.

        Args:
            value (Optional[float]): The figure.
            digits (int): The decimals.

        Returns:
            str: The figure, or the missing mark.
        """
        return self.MISSING if value is None else f"{value:.{digits}f}"

    def _share(self, value: Optional[float]) -> str:
        """Print a share in percent.

        Args:
            value (Optional[float]): The share.

        Returns:
            str: The percentage, or the missing mark.
        """
        return self.MISSING if value is None else f"{100 * value:.0f} %"

    def _years(self, report: PricingReport) -> List[int]:
        """List the years of the index.

        Args:
            report (PricingReport): The analysis.

        Returns:
            List[int]: Every year with an index point, in order.
        """
        return sorted({point.month.year for point in report.index})

    ############################
    # Publicly Exposed Methods #
    ############################

    def scope(self) -> str:
        """Print the configured scope.

        Returns:
            str: The block.
        """
        events = "; ".join(f"{event.day.isoformat()} {event.title}" for event in self.config.events)
        rules = ", ".join(rule.provider.value for rule in self.config.egress)
        systems = ", ".join(self.config.compute.systems)
        excluded = ", ".join(f"`{pattern}`" for pattern in self.config.compute.excluded)
        self.logger.debug(
            "Scope printed: %d rules studied, %d egress rules.", len(self.config.events), len(self.config.egress)
        )
        return "\n".join(
            [
                f"- **Months:** from {self.config.first_month.isoformat()}, a price counted in each month it was valid "
                "at the end of.",
                f"- **Compute:** on-demand hourly prices with a vCPU count, systems {systems} or none, services not "
                f"matching {excluded}. AWS: `RunInstances` on a shared tenancy only.",
                f"- **Egress rules:** {rules}.",
                f"- **Rules studied:** {events}, {self.config.event_window_months} months on each side.",
                f"- **Reactions and back-tests:** indexes of at least {self.config.min_months} months.",
            ]
        )

    def glossary(self) -> str:
        """Print the definition of every indicator (the glossary of the Prices card).

        Returns:
            str: The block: per indicator, its formula, terms, meaning, reading, scale, example and pitfalls.
        """
        parts: List[str] = []
        for definition in self.help.indicators:
            terms = "; ".join(f"`{term.symbol}` {term.meaning}" for term in definition.terms)
            bounds: List[str] = []
            low: Optional[float] = None
            for band in definition.scale:
                if band.upto is None:
                    span = f"≥ {low:g}" if low is not None else "any value"
                else:
                    span = f"< {band.upto:g}" if low is None else f"{low:g} to {band.upto:g}"
                bounds.append(f"{span}: {band.label} ({band.tone.value})")
                low = band.upto
            lines = [
                f"#### {definition.title}",
                "",
                f"`{definition.formula}`, where {terms}." if terms else f"`{definition.formula}`.",
                "",
                f"{definition.meaning} **How to read it:** {definition.reading}",
            ]
            if bounds:
                lines += ["", "Scale: " + "; ".join(bounds) + "."]
            if definition.example:
                lines += ["", f"*Example:* {definition.example}"]
            if definition.pitfalls:
                lines += ["", f"*Pitfalls:* {definition.pitfalls}"]
            parts.append("\n".join(lines))
        self.logger.debug("Glossary printed: %d indicators.", len(self.help.indicators))
        return "\n\n".join(parts)

    def run_stamp(self, report: PricingReport, day: date) -> str:
        """Print when and with what the results were computed.

        Args:
            report (PricingReport): The analysis.
            day (date): The day of the run.

        Returns:
            str: The block.
        """
        years = self._years(report)
        if not years:
            self.logger.warning("The analysis holds no index point: the run stamp names no month.")
        self.logger.debug("Run stamp of %s printed.", day.isoformat())
        span = f"{years[0]} to {years[-1]}" if years else "no month"
        return (
            f"Computed on {day.isoformat()} from the development database by `render-prices-doc`: "
            f"{len(report.providers)} providers, compute indexes over {span}, {len(report.changes)} provider months "
            f"of changes, latest month {report.month.isoformat() if report.month else self.MISSING}."
        )

    def providers(self, report: PricingReport) -> str:
        """Print the indicators of each provider.

        Args:
            report (PricingReport): The analysis.

        Returns:
            str: The table.
        """
        headers = self._titles(
            PricingColumn.PROVIDER,
            PricingColumn.BLOC,
            PricingColumn.PRODUCTS,
            PricingColumn.PRICED,
            PricingColumn.QUOTE,
            PricingColumn.COMPUTE,
            PricingColumn.MACHINES,
            PricingColumn.EGRESS,
            PricingColumn.REGIONS,
            PricingColumn.FREE_TIERS,
        )
        rows = [
            [
                row.provider.value,
                row.provider.bloc.value,
                f"{row.products:,}",
                self._share(row.priced),
                self._share(row.quote),
                self._number(row.compute, 4),
                f"{row.machines:,}",
                self._number(row.egress, 4),
                str(row.regions),
                str(row.free_tiers),
            ]
            for row in report.providers
        ]
        return self._table(headers, rows)

    def blocs(self, report: PricingReport) -> str:
        """Print the indicators of each bloc.

        Args:
            report (PricingReport): The analysis.

        Returns:
            str: The table.
        """
        headers = self._titles(
            PricingColumn.BLOC,
            PricingColumn.PROVIDER,
            PricingColumn.PRODUCTS,
            PricingColumn.PRICED,
            PricingColumn.QUOTE,
            PricingColumn.COMPUTE,
            PricingColumn.EGRESS,
        )
        rows = [
            [
                row.bloc.value,
                str(row.providers),
                f"{row.products:,}",
                self._share(row.priced),
                self._share(row.quote),
                self._number(row.compute, 4),
                self._number(row.egress, 4),
            ]
            for row in report.blocs
        ]
        return self._table(headers, rows)

    def index(self, report: PricingReport) -> str:
        """Print the compute index of the focus providers at the last month of each year.

        Args:
            report (PricingReport): The analysis.

        Returns:
            str: The table: the index, the median vCPU-hour price in brackets.
        """
        years = self._years(report)
        rows: List[List[str]] = []
        for provider in self.config.focus:
            series = report.series(provider)
            if not series:
                self.logger.warning("Focus provider %s has no compute index: left out of the table.", provider.value)
                continue
            last: Dict[int, Tuple[float, float]] = {point.month.year: (point.value, point.price) for point in series}
            rows.append(
                [
                    provider.value,
                    series[0].month.isoformat()[:7],
                    *(f"{last[year][0]:.0f} ({last[year][1]:.4f})" if year in last else self.MISSING for year in years),
                ]
            )
        return self._table([*self._titles(PricingColumn.PROVIDER, PricingColumn.FIRST), *map(str, years)], rows)

    def changes(self, report: PricingReport) -> str:
        """Print the yearly price changes of each provider, the months holding a key reset left out.

        Args:
            report (PricingReport): The analysis.

        Returns:
            str: The table: increases and decreases by year.
        """
        totals: Dict[Tuple[CloudProvider, int], Tuple[int, int]] = {}
        resets = 0
        for row in report.changes:
            if row.reset:
                resets += 1
                continue
            up, down = totals.get((row.provider, row.month.year), (0, 0))
            totals[(row.provider, row.month.year)] = (up + row.increases, down + row.decreases)
        years = sorted({year for _, year in totals})
        if resets:
            self.logger.debug("%d provider months holding a key reset left out of the changes.", resets)
        rows = [
            [
                provider.value,
                *(
                    f"+{totals[(provider, year)][0]} / -{totals[(provider, year)][1]}"
                    if (provider, year) in totals
                    else self.MISSING
                    for year in years
                ),
            ]
            for provider in CloudProvider
            if any((provider, year) in totals for year in years)
        ]
        return self._table([self.help.title("columns", PricingColumn.PROVIDER.value), *map(str, years)], rows)

    def reactions(self, report: PricingReport) -> str:
        """Print the lead and lag of the pairs.

        Args:
            report (PricingReport): The analysis.

        Returns:
            str: The table.
        """
        headers = self._titles(
            PricingColumn.PAIR, PricingColumn.MONTHS, PricingColumn.LAG, PricingColumn.RHO, PricingColumn.LEADS
        )
        rows = [
            [
                f"{row.first.value} / {row.second.value}",
                str(row.months),
                str(row.lag) if row.lag is not None else self.MISSING,
                self._number(row.rho, 2),
                f"{self._number(row.first_leads, 3)} / {self._number(row.second_leads, 3)}",
            ]
            for row in report.reactions
        ]
        return self._table(headers, rows)

    def events(self, report: PricingReport) -> str:
        """Print the egress effect of each rule.

        Args:
            report (PricingReport): The analysis.

        Returns:
            str: The table.
        """
        headers = self._titles(
            PricingColumn.EVENT,
            PricingColumn.PROVIDER,
            PricingColumn.EU_CHANGE,
            PricingColumn.OTHER_CHANGE,
            PricingColumn.EFFECT,
        )
        rows = [
            [
                row.event,
                row.provider.value,
                f"{self._number(row.eu_change)} ({row.eu_regions})",
                f"{self._number(row.other_change)} ({row.other_regions})",
                self._number(row.effect),
            ]
            for row in report.events
        ]
        return self._table(headers, rows)

    def backtest(self, report: PricingReport) -> str:
        """Print the forecast back-tests.

        Args:
            report (PricingReport): The analysis.

        Returns:
            str: The table.
        """
        headers = self._titles(
            PricingColumn.PROVIDER, PricingColumn.MONTHS, PricingColumn.NAIVE, PricingColumn.DRIFT, PricingColumn.RATIO
        )
        rows = [
            [
                row.provider.value,
                str(row.forecasts),
                self._number(row.naive, 4),
                self._number(row.drift, 4),
                self._number(row.ratio, 2),
            ]
            for row in report.backtests
        ]
        return self._table(headers, rows)

    def card(self, card: PricingCard, report: PricingReport) -> str:
        """Print the block of a card.

        Args:
            card (PricingCard): The card.
            report (PricingReport): The analysis.

        Returns:
            str: The block (the provider indicators for the controls).
        """
        self.logger.debug("Printing the block of the %s card.", card.value)
        match card:
            case PricingCard.BLOCS:
                return self.blocs(report)
            case PricingCard.INDEX:
                return self.index(report)
            case PricingCard.CHANGES:
                return self.changes(report)
            case PricingCard.REACTIONS:
                return self.reactions(report)
            case PricingCard.EVENTS:
                return self.events(report)
            case PricingCard.BACKTEST:
                return self.backtest(report)
            case _:
                return self.providers(report)

    def block(self, card: PricingCard) -> str:
        """Name the block of a card.

        Args:
            card (PricingCard): The card.

        Returns:
            str: The block name: the card, `providers` for the controls.
        """
        return self.PROVIDERS if card is PricingCard.CONTROLS else card.value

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
        return f"{head}{start}\n{block}\n{end}{tail}"

    def names(self) -> List[str]:
        """Get the names of every block.

        Returns:
            List[str]: The scope, the glossary, the run stamp, then one block per card.
        """
        return [self.SCOPE, self.GLOSSARY, self.RUN, *(self.block(card) for card in PricingCard)]
