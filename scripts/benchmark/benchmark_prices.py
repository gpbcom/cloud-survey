from __future__ import annotations

# Standard Library Imports.
import argparse
import asyncio
import csv
import os
import sys
from collections import Counter
from logging import Logger, getLogger
from pathlib import Path
from typing import ClassVar, List, Optional, Sequence

# First Party Imports.
from analytics.pricing.benchmark.benchmark_loader import BenchmarkLoader
from analytics.pricing.benchmark.doc.benchmark_doc_renderer import BenchmarkDocRenderer
from analytics.pricing.benchmark.price_benchmark import PriceBenchmark
from analytics.pricing.benchmark.reference_fetcher import ReferenceFetcher
from analytics.pricing.config_loader import PricingConfigLoader
from analytics.pricing.exception import PricingError
from conf import CONF_DIR, CONTRIBUTION_DOC_PATH, PRICE_BENCHMARK_DOC_PATH
from logger import setup_logging
from models.pricing.benchmark.config.benchmark_config import BenchmarkConfig
from models.pricing.benchmark.results.benchmark_report import BenchmarkReport
from models.pricing.enums import BenchmarkSource, BenchmarkStatus
from storage.exception import StorageError
from storage.storage import Storage


class PriceBenchmarkCli:
    """Benchmark the stored prices against the outside price sources: `uv run benchmark-prices`.

    Attributes:
        ROOT (ClassVar[Path]): The repository (the cache and output folders are under it).
        COLUMNS (ClassVar[List[str]]): The columns of the CSV of the matched prices.
        loader (BenchmarkLoader): Reads `conf/prices/benchmark.yaml`.
        logger (Logger): The command logger.

    Notes:
        - It reads the sources of `conf/prices/benchmark.yaml` (all, or those of `--sources`), compares their prices
          with those of the database of `CRAWLER_DATABASE_URL`, writes every price compared as CSV
          (`output/benchmark/price-benchmark-<day>.csv`), the report `docs/analysis/price-benchmark.md` and the
          summary block of `docs/analysis/project-contribution.md` (unless `--no-docs`).
        - The sources needing an API key run only when its variable is set (`GOOGLE_BILLING_API_KEY`,
          `INFRACOST_API_KEY`). The files read are kept for the day: a second run reads nothing (`--no-cache`).
        - Run it under the resource cap: the AWS price lists are 170 MB per region (streamed, never loaded whole).
    """

    ROOT: ClassVar[Path] = CONF_DIR.parents[1]
    COLUMNS: ClassVar[List[str]] = [
        "source",
        "provider",
        "item",
        "region",
        "outside_price",
        "outside_unit",
        "outside_currency",
        "stored_price",
        "difference_pct",
        "verdict",
        "stored_sku_key",
        "stored_source_kind",
        "rebuilt",
    ]

    def __init__(self, loader: Optional[BenchmarkLoader] = None, logger: Optional[Logger] = None) -> None:
        """Initialize the command.

        Args:
            loader (Optional[BenchmarkLoader]): Reads the configuration.
            logger (Optional[Logger]): The command logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.loader = loader if loader else BenchmarkLoader()

    ############################
    # Internal Helpers Methods #
    ############################

    def _arguments(self, argv: Optional[Sequence[str]]) -> argparse.Namespace:
        """Read the command line.

        Args:
            argv (Optional[Sequence[str]]): The arguments, those of the process by default.

        Returns:
            argparse.Namespace: The sources, the sample, the cache use, the CSV and the documents.
        """
        parser = argparse.ArgumentParser(
            prog="benchmark-prices",
            description="Benchmark the stored cloud prices against the outside price sources.",
        )
        parser.add_argument(
            "--sources",
            default="",
            help=f"The sources, separated by commas, every one by default: {', '.join(BenchmarkSource)}.",
        )
        parser.add_argument("--sample", type=int, default=None, help="The items asked one by one per API source.")
        parser.add_argument("--no-cache", action="store_true", help="Download every source again.")
        parser.add_argument("--csv", type=Path, default=None, help="The CSV of the prices compared.")
        parser.add_argument("--no-docs", action="store_true", help="Write the CSV only, not the documents.")
        parser.add_argument("--report", type=Path, default=PRICE_BENCHMARK_DOC_PATH, help="The report written.")
        parser.add_argument(
            "--contribution", type=Path, default=CONTRIBUTION_DOC_PATH, help="The document whose summary is replaced."
        )
        arguments = parser.parse_args(argv)
        if arguments.sample is not None and arguments.sample < 0:
            self.logger.warning("A negative sample (%d) asks no item.", arguments.sample)
        self.logger.info(
            "Benchmark asked: sources %s, sample %s, cache %s, documents %s.",
            arguments.sources or "all",
            "configured" if arguments.sample is None else arguments.sample,
            "bypassed" if arguments.no_cache else "used",
            "not written" if arguments.no_docs else f"{arguments.report} and {arguments.contribution}",
        )
        self.logger.debug("Command line read: sources %r, sample %s.", arguments.sources, arguments.sample)
        return arguments

    def _selected(self, text: str) -> List[BenchmarkSource]:
        """Read the sources asked.

        Args:
            text (str): The sources, separated by commas, every one when empty.

        Returns:
            List[BenchmarkSource]: The sources (the unknown names logged and left out).
        """
        names = [name.strip() for name in text.split(",") if name.strip()]
        known = {source.value: source for source in BenchmarkSource}
        unknown = [name for name in names if name not in known]
        if unknown:
            self.logger.warning("Unknown price sources left out: %s.", ", ".join(unknown))
        selected = [known[name] for name in names if name in known] if names else list(BenchmarkSource)
        if not selected:
            self.logger.warning("No known price source asked: nothing is benchmarked.")
        self.logger.debug("Sources benchmarked: %s.", ", ".join(source.value for source in selected))
        return selected

    async def _run(
        self, config: BenchmarkConfig, selected: List[BenchmarkSource], sample: Optional[int], use_cache: bool
    ) -> BenchmarkReport:
        """Benchmark the stored prices.

        Args:
            config (BenchmarkConfig): The sources.
            selected (List[BenchmarkSource]): The sources asked.
            sample (Optional[int]): The items asked one by one per API source.
            use_cache (bool): Whether the files kept today are read again.

        Returns:
            BenchmarkReport: The benchmark.

        Raises:
            StorageError: If the database cannot be read.
            PricingError: If the price evolution configuration cannot be read.
        """
        self.logger.debug("Reading the price evolution scope for the studies' comparison.")
        evolution = PricingConfigLoader(self.logger).load().evolution
        fetcher = ReferenceFetcher(config, self.ROOT, use_cache, self.logger)
        self.logger.debug("Opening the storage of CRAWLER_DATABASE_URL.")
        async with Storage() as storage:
            benchmark = PriceBenchmark(storage, config, fetcher, evolution, os.environ, self.logger)
            return await benchmark.run(selected, sample)

    def _write_csv(self, report: BenchmarkReport, path: Path) -> None:
        """Write every price compared as CSV.

        Args:
            report (BenchmarkReport): The benchmark.
            path (Path): The file.

        Raises:
            OSError: If it cannot be written.
        """
        self.logger.debug("Writing %d compared prices to %s.", len(report.matches), path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(self.COLUMNS)
            for match in report.matches:
                reference, stored = match.reference, match.stored
                writer.writerow(
                    [
                        reference.source.value,
                        reference.provider.value,
                        reference.item,
                        reference.region,
                        reference.price,
                        reference.unit.value,
                        reference.currency,
                        "" if match.ours is None else match.ours,
                        "" if match.difference_pct is None else match.difference_pct,
                        match.verdict.value,
                        "" if stored is None else stored.sku_key,
                        "" if stored is None else stored.source_kind,
                        "" if stored is None else str(stored.rebuilt).lower(),
                    ]
                )
        verdicts = Counter(match.verdict.value for match in report.matches)
        self.logger.info(
            "%d compared prices written to %s (%s).",
            len(report.matches),
            path,
            ", ".join(f"{count} {verdict}" for verdict, count in sorted(verdicts.items())) or "none",
        )
        if not report.matches:
            self.logger.warning("No price was compared: the CSV holds its header only.")

    def _write_docs(
        self, report: BenchmarkReport, config: BenchmarkConfig, report_path: Path, contribution: Path
    ) -> bool:
        """Write the report and the summary block of the project contribution document.

        Args:
            report (BenchmarkReport): The benchmark.
            config (BenchmarkConfig): The tolerances.
            report_path (Path): The report.
            contribution (Path): The document whose summary block is replaced.

        Returns:
            bool: Whether the summary block was found and replaced.

        Raises:
            OSError: If a document cannot be read or written.
        """
        renderer = BenchmarkDocRenderer(config, self.logger)
        report_path.write_text(renderer.document(report), encoding="utf-8")
        self.logger.info("Price benchmark report written to %s.", report_path)
        current = contribution.read_text(encoding="utf-8")
        text = renderer.splice(current, renderer.SUMMARY, renderer.summary(report))
        if text == current and renderer.START.format(name=renderer.SUMMARY) not in current:
            self.logger.error("%s has no benchmark summary markers: it is left as is.", contribution)
            return False
        contribution.write_text(text, encoding="utf-8")
        self.logger.info("Benchmark summary written to %s.", contribution)
        return True

    ############################
    # Publicly Exposed Methods #
    ############################

    def parse(self, argv: Optional[Sequence[str]] = None) -> int:
        """Run the command line.

        Args:
            argv (Optional[Sequence[str]]): The arguments, those of the process by default.

        Returns:
            int: The exit code: 0 when every source asked was compared or skipped, 1 when one failed, the database
                or a file cannot be read or written (logged).
        """
        arguments = self._arguments(argv)
        try:
            config = self.loader.load()
            report = asyncio.run(
                self._run(config, self._selected(arguments.sources), arguments.sample, not arguments.no_cache)
            )
        except PricingError as e:
            self.logger.error("%s", e)
            return 1
        except StorageError as e:
            self.logger.error("The database cannot be read: %s", e)
            return 1
        path = arguments.csv or self.ROOT / config.output_dir / f"price-benchmark-{report.day.isoformat()}.csv"
        try:
            self._write_csv(report, path)
            written = arguments.no_docs or self._write_docs(report, config, arguments.report, arguments.contribution)
        except OSError as e:
            self.logger.error("The benchmark results cannot be written: %s", e)
            return 1
        failed = [summary.source.value for summary in report.sources if summary.status is BenchmarkStatus.FAILED]
        skipped = [summary.source.value for summary in report.sources if summary.status is BenchmarkStatus.SKIPPED]
        if skipped:
            self.logger.warning(
                "The price sources %s were skipped (see their reasons in the report).", ", ".join(skipped)
            )
        for summary in report.sources:
            self.logger.info(
                "%s: %s, %d of %d prices matched, %d same, %d close, %d far.",
                summary.source.value,
                summary.status.value,
                summary.matched,
                summary.references,
                summary.same,
                summary.close,
                summary.far,
            )
        if failed:
            self.logger.error("The price sources %s could not be benchmarked.", ", ".join(failed))
        return 1 if failed or not written else 0


def main() -> int:
    """Console entry point of `uv run benchmark-prices`.

    Returns:
        int: The exit code.
    """
    setup_logging()
    return PriceBenchmarkCli().parse(sys.argv[1:])


if __name__ == "__main__":
    sys.exit(main())
