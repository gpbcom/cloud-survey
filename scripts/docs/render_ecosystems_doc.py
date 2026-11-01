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
from analytics.ecosystems.config_loader import EcosystemConfigLoader
from analytics.ecosystems.data.ecosystem_loader import EcosystemLoader
from analytics.ecosystems.doc.ecosystem_doc_renderer import EcosystemDocRenderer
from analytics.ecosystems.ecosystem_analysis import EcosystemAnalysis
from analytics.ecosystems.exception import EcosystemError
from analytics.ecosystems.help_loader import EcosystemHelpLoader
from conf import ECOSYSTEMS_DOC_PATH
from logger import setup_logging
from models.ecosystems.config.ecosystem_config import EcosystemConfig
from models.ecosystems.data.ecosystem_data import EcosystemData
from models.ecosystems.ecosystem_query import EcosystemQuery
from models.ecosystems.enums import EcosystemCard
from storage.exception import StorageError
from storage.storage import Storage


class EcosystemDocWriter:
    """Write the generated blocks of the ecosystem-cooperation results: `uv run render-ecosystems-doc [--check]`.

    Attributes:
        config_loader (EcosystemConfigLoader): Reads `conf/analysis/ecosystems.yaml`.
        help_loader (EcosystemHelpLoader): Reads the `ecosystems` block of `conf/help.yaml`.
        logger (Logger): The writer logger.

    Notes:
        - Without option it reads the marketplaces and catalogues of the database of `CRAWLER_DATABASE_URL` once,
          measures the shared partners and the encroachment, and writes every `ecosystems` block of
          `docs/analysis/market-models/10-niche-dynamics-cooperation.md`.
        - `--check` writes nothing: it fails when the scope block is out of date with the configuration, or a block
          marker is missing (for the CI and the tests, no database needed).
    """

    def __init__(
        self,
        config_loader: Optional[EcosystemConfigLoader] = None,
        help_loader: Optional[EcosystemHelpLoader] = None,
        logger: Optional[Logger] = None,
    ) -> None:
        """Initialize the writer.

        Args:
            config_loader (Optional[EcosystemConfigLoader]): Reads the configuration.
            help_loader (Optional[EcosystemHelpLoader]): Reads the help texts.
            logger (Optional[Logger]): The writer logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.config_loader = config_loader if config_loader else EcosystemConfigLoader(self.logger)
        self.help_loader = help_loader if help_loader else EcosystemHelpLoader(self.logger)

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
            prog="render-ecosystems-doc",
            description="Write the generated blocks of docs/analysis/market-models/10-niche-dynamics-cooperation.md.",
        )
        parser.add_argument("--output", type=Path, default=ECOSYSTEMS_DOC_PATH, help="The document to write.")
        parser.add_argument("--check", action="store_true", help="Only check the scope block and the markers.")
        arguments = parser.parse_args(argv)
        self.logger.debug("Command line read: output %s, check %s.", arguments.output, arguments.check)
        return arguments

    async def _data(self, config: EcosystemConfig) -> EcosystemData:
        """Read the marketplaces and the catalogues.

        Args:
            config (EcosystemConfig): The scope of the analysis.

        Returns:
            EcosystemData: The listings and the platforms' products.

        Raises:
            StorageError: If the database cannot be read.
        """
        self.logger.debug("Reading the marketplaces and the catalogues for the ecosystem analysis.")
        async with Storage() as storage:
            return await EcosystemLoader(config, self.logger).load(storage)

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
            EcosystemError: If the configuration or the help texts cannot be read.
            StorageError: If the database cannot be read.
        """
        config = self.config_loader.load()
        renderer = EcosystemDocRenderer(config, self.help_loader.load(), self.logger)
        text = renderer.splice(current, EcosystemDocRenderer.SCOPE, renderer.scope())
        if not results:
            self.logger.debug("Only the ecosystem scope block is rendered, without the database.")
            return text
        data = asyncio.run(self._data(config))
        report = EcosystemAnalysis(config, self.logger).run(EcosystemQuery(), data)
        text = renderer.splice(text, EcosystemDocRenderer.RUN, renderer.run_stamp(report, datetime.now(UTC).date()))
        for card in EcosystemCard:
            text = renderer.splice(text, renderer.block(card), renderer.card(card, report))
        self.logger.debug("%d ecosystem result blocks rendered.", len(EcosystemCard))
        return text

    def missing(self, text: str) -> List[str]:
        """List the blocks whose markers are missing.

        Args:
            text (str): The document.

        Returns:
            List[str]: The block names without both markers.
        """
        renderer = EcosystemDocRenderer(self.config_loader.load(), self.help_loader.load(), self.logger)
        missing = [
            name
            for name in renderer.names()
            if renderer.START.format(name=name) not in text or renderer.END.format(name=name) not in text
        ]
        self.logger.debug("%d ecosystem blocks without both markers.", len(missing))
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
        except EcosystemError as e:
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
                self.logger.error("%s is out of date: run `uv run render-ecosystems-doc`.", output)
                return 1
            self.logger.info("%s is up to date.", output)
            return 0
        output.write_text(text, encoding="utf-8")
        self.logger.info("Ecosystem results written to %s (%d lines).", output, len(text.splitlines()))
        return 0


def main() -> int:
    """Console entry point of `uv run render-ecosystems-doc`.

    Returns:
        int: The exit code.
    """
    setup_logging()
    return EcosystemDocWriter().parse(sys.argv[1:])


if __name__ == "__main__":
    sys.exit(main())
