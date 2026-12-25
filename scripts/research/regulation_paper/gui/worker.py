from __future__ import annotations

# Standard Library Imports.
import asyncio
from logging import Logger, getLogger
from typing import Optional

# Third Party Imports.
from PyQt6.QtCore import QObject, QThread, pyqtSignal

# First Party Imports.
from scripts.research.regulation_paper.db.database_error import DatabaseError
from scripts.research.regulation_paper.study.validation_runner import ValidationRunner


class ValidationWorker(QThread):
    """Run the validation in its own thread, sending each result to the window as soon as it is known.

    Attributes:
        progress (pyqtSignal): A progress line.
        result (pyqtSignal): A claim's result (`ClaimResult`).
        failed (pyqtSignal): Why the validation could not run.
        runner (ValidationRunner): Tests the claims.
        logger (Logger): The worker logger.
    """

    progress = pyqtSignal(str)
    result = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(
        self, runner: ValidationRunner, parent: Optional[QObject] = None, logger: Optional[Logger] = None
    ) -> None:
        """Initialize the worker, not started.

        Args:
            runner (ValidationRunner): Tests the claims.
            parent (Optional[QObject]): The parent object.
            logger (Optional[Logger]): The worker logger.
        """
        super().__init__(parent)
        self.logger = logger if logger else getLogger(__name__)
        self.runner = runner

    ############################
    # Internal Helpers Methods #
    ############################

    async def _run(self) -> None:
        """Test every claim, emitting each result.

        Raises:
            DatabaseError: If the database cannot be reached.
        """
        self.logger.debug("Test every claim, emitting each result.")
        async for claim in self.runner.run(self.progress.emit):
            self.result.emit(claim)

    ############################
    # Publicly Exposed Methods #
    ############################

    def run(self) -> None:
        """Run the validation in the thread's own event loop."""
        self.logger.info("Run the validation in the thread's own event loop.")
        try:
            asyncio.run(self._run())
        except DatabaseError as e:
            self.logger.error("The validation could not run: %s", e)
            self.failed.emit(str(e))
