from __future__ import annotations

# Standard Library Imports.
import argparse
import asyncio
import logging
import os
import sys
from datetime import date
from logging import Logger, getLogger
from pathlib import Path
from typing import ClassVar, List, Optional, Sequence

# Third Party Imports.
from PyQt6.QtWidgets import QApplication

# First Party Imports.
from scripts.research.regulation_paper.db.database_error import DatabaseError
from scripts.research.regulation_paper.db.settings_reader import SettingsReader
from scripts.research.regulation_paper.gui.style.look import StudyTheme
from scripts.research.regulation_paper.gui.window import ReportWindow
from scripts.research.regulation_paper.models.offers.offer_catalog import OfferCatalog
from scripts.research.regulation_paper.models.paper.spec import PaperSpec
from scripts.research.regulation_paper.models.providers.provider_directory import ProviderDirectory
from scripts.research.regulation_paper.models.result.claim_result import ClaimResult
from scripts.research.regulation_paper.study.results_markdown import ResultsMarkdown
from scripts.research.regulation_paper.study.spec_error import SpecError
from scripts.research.regulation_paper.study.spec_loader import SpecLoader
from scripts.research.regulation_paper.study.validation_runner import ValidationRunner


class RegulationPaperCli:
    """Validate the claims of Gans, Hervé & Masri (2023) against the project's data.

    Attributes:
        PLATFORM_THEME (ClassVar[str]): The Qt platform theme, unless the environment sets one.
        WAYLAND_DECORATION (ClassVar[str]): The Wayland window decoration, unless the environment sets one.
        logger (Logger): The command logger.

    Notes:
        A window by default, or a Markdown report.
        The study is standalone: it reads the cloud-survey PostgreSQL
        database with its own queries (address from
        `CRAWLER_DATABASE_URL`, the project's `.env` or the Docker
        default) and imports nothing from the project's packages.
    """

    PLATFORM_THEME: ClassVar[str] = "generic"
    WAYLAND_DECORATION: ClassVar[str] = "bradient"

    def __init__(self, logger: Optional[Logger] = None) -> None:
        """Initialize the command.

        Args:
            logger (Optional[Logger]): The command logger.
        """
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Internal Helpers Methods #
    ############################

    def _parse(self, argv: Sequence[str]) -> argparse.Namespace:
        """Read the command line.

        Args:
            argv (Sequence[str]): The arguments, without the program.

        Returns:
            argparse.Namespace: `text` and `export`.
        """
        self.logger.debug("Read the command line (argv=%d).", len(argv))
        parser = argparse.ArgumentParser(
            prog="validate-regulation-paper",
            description="Test the claims of 'Economic analysis of proposed regulations of cloud services in Europe' "
            "against the cloud-survey database.",
        )
        parser.add_argument("--text", action="store_true", help="print the Markdown report instead of the window")
        parser.add_argument("--export", type=Path, help="write the Markdown report to this file (implies --text)")
        return parser.parse_args(list(argv))

    def _window(self, runner: ValidationRunner) -> int:
        """Show the report window and run the validation in it.

        Args:
            runner (ValidationRunner): Tests the claims on the database.

        Returns:
            int: The application's exit code.
        """
        self.logger.debug("Show the report window and run the validation in it.")
        os.environ.setdefault("QT_QPA_PLATFORMTHEME", self.PLATFORM_THEME)
        os.environ.setdefault("QT_WAYLAND_DECORATION", self.WAYLAND_DECORATION)
        instance = QApplication.instance()
        app = instance if isinstance(instance, QApplication) else QApplication(sys.argv)
        app.setApplicationName(ReportWindow.TITLE)
        theme = StudyTheme(runner.providers)
        theme.apply(app)
        window = ReportWindow(runner.paper, runner, theme)
        window.show()
        window.start()
        return app.exec()

    async def _collect(self, runner: ValidationRunner, paper: PaperSpec) -> List[ClaimResult]:
        """Test every claim, the results in the order of `claims.yaml`.

        Args:
            runner (ValidationRunner): Tests the claims.
            paper (PaperSpec): The paper and its claims.

        Returns:
            List[ClaimResult]: The result of each claim.

        Raises:
            DatabaseError: If the database cannot be reached.
        """
        self.logger.debug("Test every claim, the results in the order of `claims.yaml`.")
        results = {result.key: result async for result in runner.run(lambda line: self.logger.info("%s", line))}
        return [results[claim.key] for claim in paper.claims if claim.key in results]

    def _text(self, runner: ValidationRunner, args: argparse.Namespace) -> int:
        """Write the Markdown report to the console or a file.

        Args:
            runner (ValidationRunner): Tests the claims on the database.
            args (argparse.Namespace): The command line.

        Returns:
            int: The exit code.
        """
        self.logger.debug("Write the Markdown report to the console or a file.")
        paper = runner.paper
        try:
            results = asyncio.run(self._collect(runner, paper))
        except DatabaseError as e:
            self.logger.error("The validation could not run: %s", e)
            return 1
        report = ResultsMarkdown().render(paper, results, date.today())
        if args.export is None:
            print(report)
            return 0
        try:
            args.export.parent.mkdir(parents=True, exist_ok=True)
            args.export.write_text(report + "\n", encoding="utf-8")
        except OSError as e:
            self.logger.error("The report cannot be written to %s: %s", args.export, e)
            return 1
        self.logger.info("Report written to %s.", args.export)
        return 0

    ############################
    # Publicly Exposed Methods #
    ############################

    def run(self, argv: Sequence[str]) -> int:
        """Run the command.

        Args:
            argv (Sequence[str]): The arguments, without the program.

        Returns:
            int: The exit code: 0 on success, 1 when the study files or the database cannot be read.
        """
        self.logger.info("Run the command (argv=%d).", len(argv))
        args = self._parse(argv)
        loader = SpecLoader()
        try:
            paper = loader.load(PaperSpec, loader.CLAIMS_PATH)
            offers = loader.load(OfferCatalog, loader.OFFERS_PATH)
            providers = loader.load(ProviderDirectory, loader.PROVIDERS_PATH)
        except SpecError as e:
            self.logger.error("%s", e)
            return 1
        runner = ValidationRunner(paper, offers, providers, SettingsReader().url())
        if args.text or args.export is not None:
            return self._text(runner, args)
        return self._window(runner)


def main() -> None:
    """Run the validation of the regulation paper (`uv run validate-regulation-paper`)."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    logger = getLogger("regulation-paper")
    logger.info("Validate the regulation paper (arguments=%s).", " ".join(sys.argv[1:]) or "none")
    sys.exit(RegulationPaperCli(logger).run(sys.argv[1:]))


if __name__ == "__main__":
    main()
