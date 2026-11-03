from __future__ import annotations

# Standard Library Imports.
import argparse
import sys
from logging import Logger, getLogger
from pathlib import Path
from typing import List, Optional, Sequence

# First Party Imports.
from analytics.archive.archive_files import ArchiveFiles
from analytics.archive.doc.archive_doc_renderer import ArchiveDocRenderer
from analytics.archive.exception import ArchiveError
from conf import PRICE_HISTORY_DOC_PATH
from logger import setup_logging


class PriceHistoryDocWriter:
    """Write the generated blocks of the archive survey: `uv run render-price-history-doc [--check]`.

    Attributes:
        files (ArchiveFiles): Reads `conf/prices/archive.yaml` and `conf/prices/archive-survey.yaml`.
        logger (Logger): The writer logger.

    Notes:
        - It reads the survey file only, never the network: the survey itself is
          `CRAWLER_SOURCE=price-history-survey`.
        - `--check` writes nothing: it fails when a block is out of date with the survey file or a marker is missing.
    """

    def __init__(self, files: Optional[ArchiveFiles] = None, logger: Optional[Logger] = None) -> None:
        """Initialize the writer.

        Args:
            files (Optional[ArchiveFiles]): Reads the configuration and the survey.
            logger (Optional[Logger]): The writer logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.files = files if files else ArchiveFiles()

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
            prog="render-price-history-doc",
            description="Write the generated blocks of docs/technical/22-price-sources.md from the archive survey.",
        )
        parser.add_argument("--output", type=Path, default=PRICE_HISTORY_DOC_PATH, help="The document to write.")
        parser.add_argument("--check", action="store_true", help="Only check that the document is up to date.")
        arguments = parser.parse_args(argv)
        self.logger.debug("Command line read: output %s, check %s.", arguments.output, arguments.check)
        return arguments

    ############################
    # Publicly Exposed Methods #
    ############################

    def render(self, current: str) -> str:
        """Print the document with its generated blocks.

        Args:
            current (str): The document as it stands.

        Returns:
            str: The document.

        Raises:
            ArchiveError: If the configuration or the survey cannot be read.
        """
        self.logger.debug("Rendering the archive survey blocks into a document of %d characters.", len(current))
        renderer = ArchiveDocRenderer(self.files.config(), self.logger)
        return renderer.render(current, self.files.survey())

    def missing(self, text: str) -> List[str]:
        """List the blocks whose markers are missing.

        Args:
            text (str): The document.

        Returns:
            List[str]: The block names without both markers.
        """
        missing = [
            name
            for name in ArchiveDocRenderer(self.files.config(), self.logger).names()
            if ArchiveDocRenderer.START.format(name=name) not in text
            or ArchiveDocRenderer.END.format(name=name) not in text
        ]
        self.logger.debug("%d archive survey blocks without both markers.", len(missing))
        return missing

    def parse(self, argv: Optional[Sequence[str]] = None) -> int:
        """Run the command line.

        Args:
            argv (Optional[Sequence[str]]): The arguments, those of the process by default.

        Returns:
            int: The exit code: 0 on success, 1 when a file fails or the document is out of date (logged).
        """
        arguments = self._arguments(argv)
        output: Path = arguments.output
        if not output.is_file():
            self.logger.warning("%s does not exist: it is read as empty.", output)
        current = output.read_text(encoding="utf-8") if output.is_file() else ""
        try:
            text = self.render(current)
            missing = self.missing(current)
        except ArchiveError as e:
            self.logger.error("%s", e)
            return 1
        if missing:
            self.logger.error("%s misses the markers of the blocks %s.", output, ", ".join(missing))
            return 1
        if arguments.check:
            if current != text:
                self.logger.error("%s is out of date: run `uv run render-price-history-doc`.", output)
                return 1
            self.logger.info("%s is up to date.", output)
            return 0
        output.write_text(text, encoding="utf-8")
        self.logger.info("Archive survey written to %s (%d lines).", output, len(text.splitlines()))
        return 0


def main() -> int:
    """Console entry point of `uv run render-price-history-doc`.

    Returns:
        int: The exit code.
    """
    setup_logging()
    return PriceHistoryDocWriter().parse(sys.argv[1:])


if __name__ == "__main__":
    sys.exit(main())
