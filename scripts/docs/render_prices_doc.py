from __future__ import annotations

# Standard Library Imports.
import argparse
import asyncio
import sys
from datetime import UTC, datetime
from logging import Logger, getLogger
from pathlib import Path
from typing import List, Optional, Sequence

# First Party Imports.
from analytics.archive.archive_files import ArchiveFiles
from analytics.archive.exception import ArchiveError
from analytics.pricing.config_loader import PricingConfigLoader
from analytics.pricing.data.pricing_loader import PricingLoader
from analytics.pricing.doc.pricing_doc_renderer import PricingDocRenderer
from analytics.pricing.exception import PricingError
from analytics.pricing.help_loader import PricingHelpLoader
from analytics.pricing.pricing_analysis import PricingAnalysis
from conf import PRICING_DOC_PATH
from logger import setup_logging
from models.pricing.config.pricing_config import PricingConfig
from models.pricing.data.pricing_data import PricingData
from models.pricing.enums import PricingCard
from storage.exception import StorageError
from storage.storage import Storage


class PricingDocWriter:
    """Write the generated blocks of the price indicators and dynamics: `uv run render-prices-doc [--check]`.

    Attributes:
        config_loader (PricingConfigLoader): Reads `conf/analysis/pricing.yaml`.
        help_loader (PricingHelpLoader): Reads the `pricing` block of `conf/help.yaml`.
        logger (Logger): The writer logger.

    Notes:
        - Without option it reads the price coverage, the free tiers and the stored price history of the database of
          `CRAWLER_DATABASE_URL` once, measures every indicator and dynamic, and writes every `pricing` block of
          `docs/analysis/price-history.md`.
        - `--check` writes nothing: it fails when the scope or glossary block is out of date with the configuration
          and the help texts, or a block marker is missing (for the CI and the tests, no database needed).
    """

    def __init__(
        self,
        config_loader: Optional[PricingConfigLoader] = None,
        help_loader: Optional[PricingHelpLoader] = None,
        logger: Optional[Logger] = None,
    ) -> None:
        """Initialize the writer.

        Args:
            config_loader (Optional[PricingConfigLoader]): Reads the configuration.
            help_loader (Optional[PricingHelpLoader]): Reads the help texts.
            logger (Optional[Logger]): The writer logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.config_loader = config_loader if config_loader else PricingConfigLoader(self.logger)
        self.help_loader = help_loader if help_loader else PricingHelpLoader(self.logger)

    ############################
    # Internal Helpers Methods #
    ############################

    def _arguments(self, argv: Optional[Sequence[str]]) -> argparse.Namespace:
        """Read the command line.

        Args:
            argv (Optional[Sequence[str]]): The arguments, those of the process by default.

        Returns:
            argparse.Namespace: The document and whether to only check it.
        """
        parser = argparse.ArgumentParser(
            prog="render-prices-doc",
            description="Write the generated blocks of docs/analysis/price-history.md.",
        )
        parser.add_argument("--output", type=Path, default=PRICING_DOC_PATH, help="The document to write.")
        parser.add_argument("--check", action="store_true", help="Only check the scope block and the markers.")
        arguments = parser.parse_args(argv)
        self.logger.debug("Command line read: output %s, check %s.", arguments.output, arguments.check)
        return arguments

    async def _data(self, config: PricingConfig) -> PricingData:
        """Read the price coverage, the free tiers and the price history.

        Args:
            config (PricingConfig): The scope of the analysis.

        Returns:
            PricingData: What the analysis measures.

        Raises:
            StorageError: If the database cannot be read.
        """
        self.logger.debug("Reading the price history for the price analysis.")
        async with Storage() as storage:
            return await PricingLoader(config, self.logger).load(storage)

    ############################
    # Publicly Exposed Methods #
    ############################

    def render(self, current: str, results: bool = True) -> str:
        """Print the document with its generated blocks.

        Args:
            current (str): The document as it stands.
            results (bool): Whether to compute the results from the database (else only the scope block).

        Returns:
            str: The document.

        Raises:
            PricingError: If the configuration or the help texts cannot be read.
            StorageError: If the database cannot be read.
        """
        config = self.config_loader.load()
        renderer = PricingDocRenderer(config, self.help_loader.load(), self.logger)
        text = renderer.splice(current, PricingDocRenderer.SCOPE, renderer.scope())
        text = renderer.splice(text, PricingDocRenderer.GLOSSARY, renderer.glossary())
        if not results:
            self.logger.debug("Only the price scope block is rendered, without the database.")
            return text
        data = asyncio.run(self._data(config))
        report = PricingAnalysis(config, ArchiveFiles().history(), self.logger).run(data)
        text = renderer.splice(text, PricingDocRenderer.RUN, renderer.run_stamp(report, datetime.now(UTC).date()))
        for card in PricingCard:
            text = renderer.splice(text, renderer.block(card), renderer.card(card, report))
        self.logger.debug("%d price result blocks rendered.", len(PricingCard))
        return text

    def missing(self, text: str) -> List[str]:
        """List the blocks whose markers are missing.

        Args:
            text (str): The document.

        Returns:
            List[str]: The block names without both markers.
        """
        renderer = PricingDocRenderer(self.config_loader.load(), self.help_loader.load(), self.logger)
        missing = [
            name
            for name in renderer.names()
            if renderer.START.format(name=name) not in text or renderer.END.format(name=name) not in text
        ]
        self.logger.debug("%d price blocks without both markers.", len(missing))
        return missing

    def parse(self, argv: Optional[Sequence[str]] = None) -> int:
        """Run the command line.

        Args:
            argv (Optional[Sequence[str]]): The arguments, those of the process by default.

        Returns:
            int: The exit code: 0 on success, 1 when a file or the database fails, or the document is out of date
                (logged).
        """
        arguments = self._arguments(argv)
        output: Path = arguments.output
        if not output.is_file():
            self.logger.warning("%s does not exist: it is read as empty.", output)
        current = output.read_text(encoding="utf-8") if output.is_file() else ""
        try:
            text = self.render(current, results=not arguments.check)
            missing = self.missing(current)
        except (PricingError, ArchiveError) as e:
            self.logger.error("%s", e)
            return 1
        except StorageError as e:
            self.logger.error("The database cannot be read: %s", e)
            return 1
        if missing:
            self.logger.error("%s misses the markers of the blocks %s.", output, ", ".join(missing))
            return 1
        if arguments.check:
            if current != text:
                self.logger.error("%s is out of date: run `uv run render-prices-doc`.", output)
                return 1
            self.logger.info("%s is up to date.", output)
            return 0
        output.write_text(text, encoding="utf-8")
        self.logger.info("Price results written to %s (%d lines).", output, len(text.splitlines()))
        return 0


def main() -> int:
    """Console entry point of `uv run render-prices-doc`.

    Returns:
        int: The exit code.
    """
    setup_logging()
    return PricingDocWriter().parse(sys.argv[1:])


if __name__ == "__main__":
    sys.exit(main())
