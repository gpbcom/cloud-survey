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
from analytics.pricing.compare.price_comparison import PriceComparison
from analytics.pricing.config_loader import PricingConfigLoader
from analytics.pricing.costing.assumptions_store import AssumptionsStore
from analytics.pricing.credibility.credibility_doc import CredibilityDoc
from analytics.pricing.credibility.reference_importer import ReferenceImporter
from analytics.pricing.credibility.simulator_credibility import SimulatorCredibility
from analytics.pricing.doc.pricing_doc_renderer import PricingDocRenderer
from analytics.pricing.exception import PricingError
from analytics.pricing.file_loader import PricingFileLoader
from analytics.pricing.help_loader import PricingHelpLoader
from conf import CREDIBILITY_DOC_PATH, GROWTH_SCENARIOS_PATH, PRICE_REGIONS_PATH
from logger import setup_logging
from models.pricing.credibility.credibility_check import CredibilityCheck
from models.pricing.growth.growth_catalog import GrowthCatalog
from models.pricing.location.region_catalog import RegionCatalog
from storage.exception import StorageError
from storage.storage import Storage


class CredibilityDocWriter:
    """Check the simulator against the reference costs and write the results: `uv run render-credibility-doc`.

    Attributes:
        logger (Logger): The writer logger.

    Notes:
        - `--import <file>` first writes the reference costs of a collected JSON file into the database (the file is
          a staging file only: the references live in `cost_references`).
        - It then simulates every use case of the references (`SimulatorCredibility`) and writes the summary, the
          checks per provider and every check of `docs/analysis/simulator-credibility.md`.
    """

    def __init__(self, logger: Optional[Logger] = None) -> None:
        """Initialize the writer.

        Args:
            logger (Optional[Logger]): The writer logger.
        """
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Internal Helpers Methods #
    ############################

    def _arguments(self, argv: Optional[Sequence[str]]) -> argparse.Namespace:
        """Read the command line.

        Args:
            argv (Optional[Sequence[str]]): The arguments, those of the process by default.

        Returns:
            argparse.Namespace: The options.
        """
        parser = argparse.ArgumentParser(description="Check the cost simulator against the reference costs.")
        parser.add_argument("--import", dest="references", type=Path, help="a collected JSON file of references")
        parser.add_argument("--output", type=Path, default=CREDIBILITY_DOC_PATH, help="the document written")
        return parser.parse_args(argv)

    async def _checks(self, references: Optional[Path]) -> List[CredibilityCheck]:
        """Import the references if asked, then check the simulator against every stored reference.

        Args:
            references (Optional[Path]): A collected JSON file to import first, if any.

        Returns:
            List[CredibilityCheck]: The checks.

        Raises:
            PricingError: If a configuration or the collected file cannot be read.
            StorageError: If the database cannot be read or written.
        """
        files = PricingFileLoader(self.logger)
        async with Storage() as storage:
            if references is not None:
                importer = ReferenceImporter(self.logger)
                read, skipped = importer.read(references)
                created, updated = await importer.write(storage, read)
                self.logger.info(
                    "References imported: %d created, %d updated, %d skipped.", created, updated, len(skipped)
                )
            comparison = PriceComparison(
                storage,
                PricingConfigLoader(self.logger).load().evolution,
                files.load(RegionCatalog, PRICE_REGIONS_PATH),
                files.load(GrowthCatalog, GROWTH_SCENARIOS_PATH),
                await AssumptionsStore(storage, logger=self.logger).load(),
                self.logger,
            )
            stored = await comparison.stored_regions()
            profiles = {profile.name: profile for profile in await storage.usage_profiles.list()}
            return await SimulatorCredibility(self.logger).run(
                comparison, await storage.cost_references.list(), profiles, stored
            )

    ############################
    # Publicly Exposed Methods #
    ############################

    def parse(self, argv: Optional[Sequence[str]] = None) -> int:
        """Run the command line.

        Args:
            argv (Optional[Sequence[str]]): The arguments, those of the process by default.

        Returns:
            int: The exit code: 0 on success, 1 when a file or the database fails (logged).
        """
        arguments = self._arguments(argv)
        output: Path = arguments.output
        try:
            checks = asyncio.run(self._checks(arguments.references))
            renderer = PricingDocRenderer(
                PricingConfigLoader(self.logger).load(), PricingHelpLoader(self.logger).load()
            )
        except PricingError as e:
            self.logger.error("%s", e)
            return 1
        except StorageError as e:
            self.logger.error("The database cannot be read: %s", e)
            return 1
        if not output.is_file():
            self.logger.error("%s does not exist: write it with its markers first.", output)
            return 1
        doc = CredibilityDoc(self.logger)
        text = output.read_text(encoding="utf-8")
        summary = SimulatorCredibility(self.logger).summary(checks)
        text = renderer.splice(text, doc.SUMMARY, doc.summary(summary, datetime.now(UTC).date()))
        text = renderer.splice(text, doc.PROVIDERS, doc.providers(checks))
        text = renderer.splice(text, doc.CHECKS, doc.checks(checks))
        output.write_text(text, encoding="utf-8")
        self.logger.info("Credibility of the simulator written to %s: %d checks.", output, len(checks))
        return 0


def main() -> int:
    """Console entry point of `uv run render-credibility-doc`.

    Returns:
        int: The exit code.
    """
    setup_logging()
    return CredibilityDocWriter().parse(sys.argv[1:])


if __name__ == "__main__":
    sys.exit(main())
