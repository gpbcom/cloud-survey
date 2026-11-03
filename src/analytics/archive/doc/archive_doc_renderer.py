from __future__ import annotations

# Standard Library Imports.
from datetime import date
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional

# First Party Imports.
from models.archive.config.archive_config import ArchiveConfig
from models.archive.enums import ArchiveKind, ArchiveMatch, ArchiveName
from models.archive.survey.archive_survey import ArchiveSurvey
from models.archive.survey.archive_survey_row import ArchiveSurveyRow


class ArchiveDocRenderer:
    """Print the generated blocks of the archive survey in `docs/technical/22-price-sources.md`.

    Attributes:
        START (ClassVar[str]): The opening marker of a block.
        END (ClassVar[str]): The closing marker of a block.
        STAMP (ClassVar[str]): The block saying when the survey ran and what it covers.
        PROVIDERS (ClassVar[str]): The block of the earliest capture of each provider.
        TARGETS (ClassVar[str]): The block of every target surveyed.
        SOURCES (ClassVar[str]): The block of what the archives hold of the live price sources, and of Common Crawl.
        AWS (ClassVar[str]): The block of the AWS Price List archive.
        MISSING (ClassVar[str]): The cell of a value not known.
        config (ArchiveConfig): The targets of each provider.
        logger (Logger): The renderer logger.
    """

    START: ClassVar[str] = "<!-- archive:{name}:start -->"
    END: ClassVar[str] = "<!-- archive:{name}:end -->"
    STAMP: ClassVar[str] = "stamp"
    PROVIDERS: ClassVar[str] = "providers"
    TARGETS: ClassVar[str] = "targets"
    SOURCES: ClassVar[str] = "sources"
    AWS: ClassVar[str] = "aws"
    MISSING: ClassVar[str] = "-"

    def __init__(self, config: ArchiveConfig, logger: Optional[Logger] = None) -> None:
        """Initialize the renderer.

        Args:
            config (ArchiveConfig): The targets of each provider.
            logger (Optional[Logger]): The renderer logger.
        """
        self.config = config
        self.logger = logger if logger else getLogger(__name__)
        self.logger.debug("Archive survey renderer ready.")

    ############################
    # Internal Helpers Methods #
    ############################

    def _table(self, headers: List[str], rows: List[List[str]]) -> str:
        """Print a Markdown table.

        Args:
            headers (List[str]): The column titles.
            rows (List[List[str]]): The cells.

        Returns:
            str: The table.
        """
        self.logger.debug("Markdown table of %d columns and %d rows.", len(headers), len(rows))
        lines = [f"| {' | '.join(headers)} |", f"|{'---|' * len(headers)}"]
        lines.extend(f"| {' | '.join(row)} |" for row in rows)
        return "\n".join(lines)

    def _day(self, day: Optional[date]) -> str:
        """Print a day.

        Args:
            day (Optional[date]): The day, `None` when not known.

        Returns:
            str: The ISO day, or the missing mark.
        """
        return day.isoformat() if day else self.MISSING

    def _captures(self, row: ArchiveSurveyRow) -> str:
        """Print what a target holds.

        Args:
            row (ArchiveSurveyRow): The target.

        Returns:
            str: The months captured, or the URLs captured (marked when the listing was cut).
        """
        if row.match is ArchiveMatch.PREFIX:
            return f"{row.captures:,} URLs" + (" or more" if row.truncated else "")
        return f"{row.captures:,} months"

    def _years(self, rows: List[ArchiveSurveyRow]) -> str:
        """Print what some targets of a provider hold in an archive: how many are captured, over which years.

        Args:
            rows (List[ArchiveSurveyRow]): The targets.

        Returns:
            str: `n of m captured`, with the first and last years captured and their number, the missing mark
                without target.
        """
        if not rows:
            self.logger.warning("A provider has no archive target: its cell shows the missing mark.")
            return self.MISSING
        years = sorted({year for row in rows for year in row.years})
        self.logger.debug("%d targets captured over %d years.", sum(1 for row in rows if row.captures), len(years))
        span = f", {years[0]} to {years[-1]} ({len(years)} years)" if years else ""
        return f"{sum(1 for row in rows if row.captures)} of {len(rows)} captured{span}"

    ############################
    # Publicly Exposed Methods #
    ############################

    def stamp(self, survey: ArchiveSurvey) -> str:
        """Print when the survey ran and what it covers.

        Args:
            survey (ArchiveSurvey): The survey.

        Returns:
            str: The block.
        """
        if survey.surveyed_on is None:
            self.logger.warning("The archive survey never ran: the stamp block says so.")
            return "Not surveyed yet: run `CRAWLER_SOURCE=price-history-survey`."
        captured = [provider for provider in survey.providers() if survey.earliest(provider) is not None]
        self.logger.debug(
            "Archive stamp printed: %d targets, %d providers with a capture.", len(survey.rows), len(captured)
        )
        return (
            f"Surveyed on {survey.surveyed_on.isoformat()}: {len(survey.rows)} targets of "
            f"{len(survey.providers())} providers ({self.config.targets()} configured), "
            f"{len(captured)} providers with at least one capture."
        )

    def providers(self, survey: ArchiveSurvey) -> str:
        """Print the earliest capture of each provider, and its best-covered page.

        Args:
            survey (ArchiveSurvey): The survey.

        Returns:
            str: The table, the earliest providers first.
        """
        rows: List[List[str]] = []
        for provider in sorted(survey.providers(), key=lambda p: (survey.earliest(p) is None, survey.earliest(p))):
            own = survey.of(provider)
            earliest = survey.earliest(provider)
            pages = [row for row in own if row.match is ArchiveMatch.EXACT and row.captures]
            best = max(pages, key=lambda row: row.captures, default=None)
            rows.append(
                [
                    provider.value,
                    earliest.isoformat() if earliest else "never",
                    f"{sum(1 for row in own if row.captures)} of {len(own)}",
                    f"`{best.url}`, {best.captures} months from {best.first}" if best and best.first else self.MISSING,
                ]
            )
        self.logger.debug("Archive providers table printed: %d providers.", len(rows))
        return self._table(["Provider", "Earliest capture", "Targets captured", "Best-covered page"], rows)

    def targets(self, survey: ArchiveSurvey) -> str:
        """Print every target surveyed.

        Args:
            survey (ArchiveSurvey): The survey.

        Returns:
            str: The table, in configuration order.
        """
        rows = [
            [
                row.provider.value,
                f"`{row.url}`" + (f" (URLs containing `{row.contains}`)" if row.contains else ""),
                row.kind.value,
                row.match.value,
                row.archive.value,
                self._captures(row),
                row.first.isoformat() if row.first else self.MISSING,
                row.last.isoformat() if row.last else self.MISSING,
                str(len(row.years)) if row.years else self.MISSING,
            ]
            for row in survey.rows
        ]
        self.logger.debug("Archive targets table printed: %d targets.", len(rows))
        return self._table(
            ["Provider", "Target", "Kind", "Match", "Archive", "Captured", "First", "Last", "Years"], rows
        )

    def sources(self, survey: ArchiveSurvey) -> str:
        """Print, per provider, what the Internet Archive holds of its live price sources and what Common Crawl holds.

        Args:
            survey (ArchiveSurvey): The survey.

        Returns:
            str: The table, in provider order, the providers without source target nor Common Crawl row left out.
        """
        rows: List[List[str]] = []
        for provider in survey.providers():
            sources = [row for row in survey.of(provider) if row.kind is ArchiveKind.SOURCE]
            common = survey.of(provider, ArchiveName.COMMON_CRAWL)
            if sources or common:
                rows.append([provider.value, self._years(sources), self._years(common)])
        self.logger.debug("Archive sources table printed: %d providers.", len(rows))
        return self._table(["Provider", "Live price sources (Internet Archive)", "Common Crawl targets"], rows)

    def aws(self, survey: ArchiveSurvey) -> str:
        """Print the versions of the AWS Price List archive: the key offers, then every offer by its first year.

        Args:
            survey (ArchiveSurvey): The survey.

        Returns:
            str: The block.
        """
        if survey.offers_on is None or not survey.offers:
            self.logger.warning("The AWS Price List archive was never surveyed: the AWS block says so.")
            return "Not surveyed yet: run `CRAWLER_SOURCE=price-history-survey CRAWLER_TARGET=aws-versions`."
        offers = {row.offer: row for row in survey.offers}
        total = sum(row.versions for row in survey.offers)
        lines = [
            f"Surveyed on {survey.offers_on.isoformat()}: {len(survey.offers)} offers, {total:,} versions.",
            "",
        ]
        key_rows = [
            [
                f"`{code}`",
                str(offers[code].versions),
                self._day(offers[code].first),
                self._day(offers[code].last),
            ]
            for code in self.config.aws_key_offers
            if code in offers
        ]
        lines.append(self._table(["Offer", "Versions", "Oldest version", "Newest version"], key_rows))
        years: Dict[int, List[int]] = {}
        for row in survey.offers:
            if row.first is not None:
                years.setdefault(row.first.year, []).append(row.versions)
        year_rows = [
            [str(year), str(len(counts)), f"{sum(counts):,}", f"{max(counts)}"]
            for year, counts in sorted(years.items())
        ]
        lines.extend(
            ["", self._table(["Oldest version in", "Offers", "Versions", "Most versions of one offer"], year_rows)]
        )
        self.logger.debug(
            "AWS archive block printed: %d offers, %d key offers, %d years.", len(offers), len(key_rows), len(years)
        )
        return "\n".join(lines)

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
        self.logger.debug("The %s block is written (%d characters).", name, len(block))
        return f"{head}{start}\n{block}\n{end}{tail}"

    def names(self) -> List[str]:
        """Get the names of every block.

        Returns:
            List[str]: The stamp, the providers, the sources, the targets and the AWS archive.
        """
        return [self.STAMP, self.PROVIDERS, self.SOURCES, self.TARGETS, self.AWS]

    def render(self, text: str, survey: ArchiveSurvey) -> str:
        """Write every block of the survey into the document.

        Args:
            text (str): The document.
            survey (ArchiveSurvey): The survey.

        Returns:
            str: The document with its blocks replaced.
        """
        self.logger.debug("Rendering the archive blocks of a %d-character document.", len(text))
        text = self.splice(text, self.STAMP, self.stamp(survey))
        text = self.splice(text, self.PROVIDERS, self.providers(survey))
        text = self.splice(text, self.SOURCES, self.sources(survey))
        text = self.splice(text, self.TARGETS, self.targets(survey))
        text = self.splice(text, self.AWS, self.aws(survey))
        self.logger.info(
            "Archive survey blocks rendered: %d blocks of %d targets.", len(self.names()), len(survey.rows)
        )
        return text
