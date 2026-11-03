from __future__ import annotations

# Standard Library Imports.
from collections import Counter
from decimal import Decimal
from logging import Logger, getLogger
from statistics import median
from typing import ClassVar, Dict, List, Optional

# First Party Imports.
from models.pricing.benchmark.config.benchmark_config import BenchmarkConfig
from models.pricing.benchmark.prices.price_match import PriceMatch
from models.pricing.benchmark.results.benchmark_report import BenchmarkReport
from models.pricing.benchmark.results.dates.effective_date_check import EffectiveDateCheck
from models.pricing.benchmark.results.history_check import HistoryCheck
from models.pricing.benchmark.results.source_benchmark import SourceBenchmark
from models.pricing.benchmark.results.timeline.dated_benchmark import DatedBenchmark
from models.pricing.benchmark.results.timeline.timeline_check import TimelineCheck
from models.pricing.enums import BenchmarkSource, BenchmarkStatus, DateVerdict


class BenchmarkDocRenderer:
    """Write the price benchmark report, and its summary block in the project contribution document.

    Attributes:
        START (ClassVar[str]): The opening marker of a block.
        END (ClassVar[str]): The closing marker of a block.
        SUMMARY (ClassVar[str]): The summary block of `docs/analysis/project-contribution.md`.
        KEY_WIDTH (ClassVar[int]): The longest stored key shown.
        VERDICTS (ClassVar[Dict[DateVerdict, str]]): How each date verdict is written.
        config (BenchmarkConfig): The tolerances.
        logger (Logger): The renderer logger.

    Notes:
        - `docs/analysis/price-benchmark.md` is written whole, every run.
        - The summary replaces what stands between `<!-- benchmark:summary:start -->` and its end marker.
    """

    START: ClassVar[str] = "<!-- benchmark:{name}:start -->"
    END: ClassVar[str] = "<!-- benchmark:{name}:end -->"
    SUMMARY: ClassVar[str] = "summary"
    KEY_WIDTH: ClassVar[int] = 60
    VERDICTS: ClassVar[Dict[DateVerdict, str]] = {
        DateVerdict.AGREES: "agree within a month",
        DateVerdict.LATER_COVERAGE: "start before the stored history",
        DateVerdict.LATE: "reach the stored history late",
        DateVerdict.EARLY: "are stored before their official start",
        DateVerdict.MISSING: "never stored at that price",
    }

    def __init__(self, config: BenchmarkConfig, logger: Optional[Logger] = None) -> None:
        """Initialize the renderer.

        Args:
            config (BenchmarkConfig): The tolerances.
            logger (Optional[Logger]): The renderer logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.config = config
        self.logger.debug("Benchmark document renderer ready.")

    ############################
    # Internal Helpers Methods #
    ############################

    def _cell(self, text: str) -> str:
        """Write a text as a table cell.

        Args:
            text (str): The text.

        Returns:
            str: The text with its pipes escaped.
        """
        return text.replace("|", "\\|")

    def _gap(self, value: Optional[Decimal], unit: str = " %") -> str:
        """Write a signed difference.

        Args:
            value (Optional[Decimal]): The difference.
            unit (str): Its unit.

        Returns:
            str: `+1.20 %`, or an en dash when there is none.
        """
        return "-" if value is None else f"{value:+.2f}{unit}"

    def _amount(self, value: Optional[Decimal]) -> str:
        """Write a price.

        Args:
            value (Optional[Decimal]): The price.

        Returns:
            str: Up to 6 decimals, trailing zeros dropped, an en dash when there is none.
        """
        if value is None:
            return "-"
        text = f"{value:.6f}".rstrip("0").rstrip(".")
        return text or "0"

    def _status(self, summary: SourceBenchmark) -> str:
        """Write the status of a source.

        Args:
            summary (SourceBenchmark): The source's comparison.

        Returns:
            str: `compared`, or why it was not.
        """
        if summary.status is BenchmarkStatus.OK:
            return "compared"
        return f"{summary.status.value}: {summary.reason}" if summary.reason else summary.status.value

    def _sources(self, report: BenchmarkReport) -> List[str]:
        """Write the table of the sources of current prices.

        Args:
            report (BenchmarkReport): The benchmark.

        Returns:
            List[str]: The table's lines.
        """
        same, close = self.config.same_pct, self.config.close_pct
        lines = [
            f"| Source | Kind | Status | Outside prices | Matched | Same (±{same} %) | Close (±{close} %) | Far "
            "| Median gap |",
            "|---|---|---|---:|---:|---:|---:|---:|---:|",
        ]
        for summary in report.sources:
            median_gap = "-" if summary.median_abs_pct is None else f"{summary.median_abs_pct:.2f} %"
            lines.append(
                f"| {self._cell(summary.title)} | {summary.kind.value} | {self._cell(self._status(summary))} | "
                f"{summary.references:,} | {summary.matched:,} | {summary.same:,} | {summary.close:,} | "
                f"{summary.far:,} | {median_gap} |"
            )
        self.logger.debug("Sources table written: %d sources.", len(report.sources))
        return lines

    def _outlier(self, match: PriceMatch) -> str:
        """Write a row of the farthest prices.

        Args:
            match (PriceMatch): The outside price and the stored one.

        Returns:
            str: The row.
        """
        reference = match.reference
        stored = match.stored
        key = stored.sku_key if stored is not None else ""
        shown = key if len(key) <= self.KEY_WIDTH else f"{key[: self.KEY_WIDTH - 1]}…"
        rebuilt = " (rebuilt)" if stored is not None and stored.rebuilt else ""
        return (
            f"| {reference.provider.value} | {self._cell(reference.item)} | {reference.region} | "
            f"{self._amount(reference.price)} {reference.currency}/{reference.unit.value} | "
            f"{self._amount(match.ours)}{rebuilt} | {self._gap(match.difference_pct)} | `{self._cell(shown)}` |"
        )

    def _outliers(self, report: BenchmarkReport) -> List[str]:
        """Write the farthest prices of each source.

        Args:
            report (BenchmarkReport): The benchmark.

        Returns:
            List[str]: One table per source with prices that are not the same.
        """
        lines: List[str] = []
        for summary in report.sources:
            if not summary.outliers:
                continue
            lines += [
                "",
                f"### {summary.title}",
                "",
                "| Provider | Item | Region | Outside | Stored | Gap | Stored key |",
                "|---|---|---|---:|---:|---:|---|",
            ]
            lines += [self._outlier(match) for match in summary.outliers]
        self.logger.debug("%d outlier tables written.", sum(1 for summary in report.sources if summary.outliers))
        return lines or ["", "Every matched price is the same as the outside one."]

    def _check(self, check: HistoryCheck) -> List[str]:
        """Write a history check.

        Args:
            check (HistoryCheck): The check.

        Returns:
            List[str]: Its title, table and notes.
        """
        lines = ["", f"### {check.title} ({check.key})", ""]
        if check.status is not BenchmarkStatus.OK:
            self.logger.debug("The history check %s is written as not compared.", check.key)
            return [*lines, f"Not compared: {check.reason}."]
        literature = check.source is BenchmarkSource.LITERATURE
        when = "Years" if literature else "Month"
        gap_unit = " points" if literature else " %"
        lines += [f"| {when} | Outside ({check.unit}) | Stored | Gap |", "|---|---:|---:|---:|"]
        lines += [
            f"| {point.label} | {self._amount(point.reference)} | {self._amount(point.ours)} | "
            f"{self._gap(point.difference, gap_unit)} |"
            for point in check.points
        ]
        if check.first is not None and check.last is not None:
            lines += ["", f"Stored history: {check.first:%Y-%m} to {check.last:%Y-%m}."]
        lines += ["", *(f"- {note}" for note in check.notes)] if check.notes else []
        return lines

    def _timeline(self, check: TimelineCheck) -> List[str]:
        """Write the comparison of the stored history with an official price list over time.

        Args:
            check (TimelineCheck): The comparison.

        Returns:
            List[str]: Its title, table of days and notes.
        """
        lines = ["", f"### {check.title} ({', '.join(check.regions) or 'no region'})", ""]
        if check.status is not BenchmarkStatus.OK:
            self.logger.debug("The timeline %s is written as not compared.", check.source.value)
            return [*lines, f"Not compared: {check.reason}."]
        lines += [
            "| Day | Official version | Merged by the backfill | Official prices | Matched | Same | Close | Far | "
            "Median gap | Farthest |",
            "|---|---|---|---:|---:|---:|---:|---:|---:|---|",
        ]
        for entry in check.days:
            summary = entry.summary
            median_gap = "-" if summary.median_abs_pct is None else f"{summary.median_abs_pct:.2f} %"
            farthest = ", ".join(
                f"{match.reference.item} {self._gap(match.difference_pct)}" for match in summary.outliers
            )
            lines.append(
                f"| {entry.day.isoformat()} | {entry.version} | {'yes' if entry.merged else 'no'} | "
                f"{summary.references:,} | {summary.matched:,} | {summary.same:,} | {summary.close:,} | "
                f"{summary.far:,} | {median_gap} | {self._cell(farthest) or '-'} |"
            )
        day_notes = [f"- {entry.day.isoformat()}: {note}" for entry in check.days for note in entry.summary.notes]
        lines += ["", *day_notes] if day_notes else []
        lines += ["", *(f"- {note}" for note in check.notes)] if check.notes else []
        self.logger.debug(
            "Timeline %s written: %d days, %d day notes.", check.source.value, len(check.days), len(day_notes)
        )
        return lines

    def _dates(self, check: EffectiveDateCheck) -> List[str]:
        """Write the comparison of the stored history with official effective dates.

        Args:
            check (EffectiveDateCheck): The comparison.

        Returns:
            List[str]: Its title, verdict counts, table of the disagreements and notes.
        """
        lines = ["", f"### {check.title}", ""]
        if check.status is not BenchmarkStatus.OK:
            self.logger.debug("The date check %s is written as not compared.", check.source.value)
            return [*lines, f"Not compared: {check.reason}."]
        counts = Counter(match.verdict for match in check.matches)
        lines.append(
            f"{len(check.matches)} official prices dated: "
            + ", ".join(f"{counts[verdict]} {self.VERDICTS[verdict]}" for verdict in DateVerdict if counts[verdict])
            + "."
        )
        disagreements = [match for match in check.matches if match.verdict is not DateVerdict.AGREES]
        if disagreements:
            lines += [
                "",
                "| Item | Region | Official price | Official since | Stored since | Stored history from | Lag "
                "| Verdict |",
                "|---|---|---:|---|---|---|---:|---|",
            ]
            lines += [
                f"| {self._cell(match.item)} | {match.region} | {self._amount(match.price)} {match.currency} | "
                f"{match.official_since.isoformat()} | {match.stored_since or '-'} | {match.stored_first or '-'} | "
                f"{'-' if match.lag_months is None else f'{match.lag_months:+d} months'} | "
                f"{self.VERDICTS[match.verdict]} |"
                for match in disagreements
            ]
        lines += ["", *(f"- {note}" for note in check.notes)] if check.notes else []
        self.logger.debug("Date check %s written: %d disagreements.", check.source.value, len(disagreements))
        return lines

    def _over_time_lines(self, report: BenchmarkReport) -> List[str]:
        """Sum up the comparisons with the official sources over time, one line each.

        Args:
            report (BenchmarkReport): The benchmark.

        Returns:
            List[str]: One line per timeline and date check.
        """
        lines: List[str] = []
        for timeline in report.timelines:
            if timeline.status is not BenchmarkStatus.OK or not timeline.days:
                self.logger.warning("Timeline %s not compared: %s.", timeline.title, timeline.reason or "no day")
                lines.append(f"- {timeline.title}: not compared ({timeline.reason or 'no day'}).")
                continue
            agreeing = [
                (entry.summary.same + entry.summary.close) / entry.summary.matched
                for entry in timeline.days
                if entry.summary.matched
            ]
            worst = min(timeline.days, key=self._agreement)
            lines.append(
                f"- {timeline.title}: {len(timeline.days)} days from {timeline.days[0].day.year}, the same or close "
                f"for {min(agreeing, default=0):.0%} to {max(agreeing, default=0):.0%} of the matched prices, "
                f"the lowest on {worst.day.isoformat()} (version {'merged' if worst.merged else 'not merged'})."
            )
        for check in report.dates:
            if check.status is not BenchmarkStatus.OK:
                self.logger.warning("Date check %s not compared: %s.", check.title, check.reason)
                lines.append(f"- {check.title}: not compared ({check.reason}).")
                continue
            counts = Counter(match.verdict for match in check.matches)
            lines.append(
                f"- {check.title}: {len(check.matches)} prices, "
                + ", ".join(f"{counts[verdict]} {self.VERDICTS[verdict]}" for verdict in DateVerdict if counts[verdict])
                + "."
            )
        self.logger.debug(
            "Over-time summary written: %d timelines, %d date checks.", len(report.timelines), len(report.dates)
        )
        return lines

    def _agreement(self, entry: DatedBenchmark) -> float:
        """Measure how much of a day's matched prices agree.

        Args:
            entry (DatedBenchmark): The day's comparison.

        Returns:
            float: The share of matched prices the same or close (1 when none matched).
        """
        summary = entry.summary
        return (summary.same + summary.close) / summary.matched if summary.matched else 1.0

    def _history_line(self, check: HistoryCheck) -> str:
        """Sum up a history check in one line.

        Args:
            check (HistoryCheck): The check.

        Returns:
            str: The line.
        """
        if check.status is not BenchmarkStatus.OK:
            self.logger.warning("History check %s not compared: %s.", check.title, check.reason)
            return f"- {check.title}: not compared ({check.reason})."
        self.logger.debug("History check %s summed up: %d points.", check.title, len(check.points))
        if check.source is BenchmarkSource.LITERATURE and check.points:
            lines = ", ".join(
                f"{point.label} {'no change' if point.ours is None else f'{point.ours:+.2f} %'}"
                for point in check.points
            )
            study = check.points[0].reference
            return f"- {check.key} {check.title}: study {study:+.2f} % a year, stored lines {lines} a year."
        gaps = [abs(point.difference) for point in check.points if point.difference is not None]
        median_gap = f", median gap {Decimal(median(gaps)):.2f} %" if gaps else ""
        return f"- {check.title}: {len(gaps)} of {len(check.points)} datahub values have a stored price{median_gap}."

    ############################
    # Publicly Exposed Methods #
    ############################

    def document(self, report: BenchmarkReport) -> str:
        """Write the whole benchmark report.

        Args:
            report (BenchmarkReport): The benchmark.

        Returns:
            str: `docs/analysis/price-benchmark.md`.
        """
        notes = [f"- **{summary.title}:** {note}" for summary in report.sources for note in summary.notes]
        credits = sorted({summary.credit for summary in report.sources if summary.credit})
        lines = [
            "# Price benchmark",
            "",
            "<!-- Written by `uv run benchmark-prices`: edit conf/prices/benchmark.yaml, not this file. -->",
            "",
            f"The prices the crawler stored, compared on {report.day.isoformat()} with the outside sources of "
            "section 4.5 of [what this project could bring](project-contribution.md#45-other-price-sources-compared).",
            "",
            f"- A stored price is **the same** within ±{self.config.same_pct} % of the outside one, **close** within "
            f"±{self.config.close_pct} %, **far** beyond. The gap is in percent of the outside price, positive when "
            "the stored one is higher.",
            "- The stored price is brought to the outside one's unit (an hourly price times 730 for a monthly one) and "
            "currency (at the rate the source used when it gives one, else the latest stored rate).",
            "- Only on-demand Linux prices are compared. A Google machine is rebuilt from its family's stored core "
            "and memory prices.",
            "- Every matched price is in the CSV of the run (`output/benchmark/`).",
            "",
            "## Current prices",
            "",
            *self._sources(report),
        ]
        if notes:
            lines += ["", *notes]
        lines += ["", "## Farthest prices", *self._outliers(report), "", "## Histories"]
        for check in report.history:
            lines += self._check(check)
        if not report.history:
            lines += ["", "No history was compared."]
        if report.timelines or report.dates:
            lines += ["", "## Official sources over time"]
            for timeline in report.timelines:
                lines += self._timeline(timeline)
            for dated in report.dates:
                lines += self._dates(dated)
        lines += ["", "## Sources not benchmarked", ""]
        lines += [f"- **{name}:** {reason}" for name, reason in report.not_automatable.items()]
        if credits:
            lines += ["", "## Credits", "", *(f"- {credit}" for credit in credits)]
        self.logger.debug("Price benchmark report written: %d lines.", len(lines))
        return "\n".join(lines) + "\n"

    def summary(self, report: BenchmarkReport) -> str:
        """Write the summary block of the project contribution document.

        Args:
            report (BenchmarkReport): The benchmark.

        Returns:
            str: The block, without its markers.
        """
        lines = [
            f"**Benchmark against the other sources** (`uv run benchmark-prices`, {report.day.isoformat()}, details "
            "in [the price benchmark](price-benchmark.md)):",
            "",
            "| Source | Status | Matched / outside prices | Same or close | Median gap |",
            "|---|---|---:|---:|---:|",
        ]
        for summary in report.sources:
            median_gap = "-" if summary.median_abs_pct is None else f"{summary.median_abs_pct:.2f} %"
            agreeing = f"{(summary.same + summary.close) / summary.matched:.0%}" if summary.matched else "-"
            lines.append(
                f"| {self._cell(summary.title)} | {self._cell(self._status(summary))} | "
                f"{summary.matched:,} / {summary.references:,} | {agreeing} | {median_gap} |"
            )
        if report.history:
            lines += ["", *(self._history_line(check) for check in report.history)]
        over_time = self._over_time_lines(report)
        if over_time:
            lines += ["", "Over time, against the official sources:", "", *over_time]
        if not report.sources:
            self.logger.warning("The benchmark summary has no source.")
        self.logger.debug(
            "Benchmark summary written: %d sources, %d history lines.", len(report.sources), len(report.history)
        )
        return "\n".join(lines)

    def splice(self, text: str, name: str, block: str) -> str:
        """Replace a block of a document.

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
        old, tail = rest.split(end, 1)
        self.logger.debug(
            "The %s block replaced: %d lines before, %d after.", name, old.count("\n"), block.count("\n") + 1
        )
        return f"{head}{start}\n{block}\n{end}{tail}"
