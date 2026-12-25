from __future__ import annotations

# Standard Library Imports.
import re
from datetime import date
from logging import Logger, getLogger
from typing import ClassVar, Optional, Pattern


class QuarterClock:
    """Count in quarters: the `YYYYQn` periods of the provider metrics as consecutive integers.

    Attributes:
        PATTERN (ClassVar[Pattern[str]]): A quarter, written `YYYYQn`.
        logger (Logger): The clock logger.
    """

    PATTERN: ClassVar[Pattern[str]] = re.compile(r"^(\d{4})Q([1-4])$")

    def __init__(self, logger: Optional[Logger] = None) -> None:
        """Initialize the clock.

        Args:
            logger (Optional[Logger]): The clock logger.
        """
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Publicly Exposed Methods #
    ############################

    def index(self, period: str) -> Optional[int]:
        """Number a quarter.

        Args:
            period (str): The quarter, written `YYYYQn`.

        Returns:
            Optional[int]: Its number (four per year), `None` when it is not a quarter.
        """
        self.logger.info("Number a quarter (period=%s).", period)
        match = self.PATTERN.match(period)
        return int(match.group(1)) * 4 + int(match.group(2)) - 1 if match else None

    def of(self, day: date) -> int:
        """Number the quarter of a day.

        Args:
            day (date): The day.

        Returns:
            int: The number of its quarter.
        """
        self.logger.info("Number the quarter of a day (day=%s).", day)
        return day.year * 4 + (day.month - 1) // 3

    def label(self, index: int) -> str:
        """Write a numbered quarter.

        Args:
            index (int): The number of the quarter.

        Returns:
            str: The quarter, written `YYYYQn`.
        """
        self.logger.info("Write a numbered quarter (index=%s).", index)
        return f"{index // 4}Q{index % 4 + 1}"

    def start(self, index: int) -> date:
        """Get the first day of a numbered quarter.

        Args:
            index (int): The number of the quarter.

        Returns:
            date: Its first day.
        """
        self.logger.info("Get the first day of a numbered quarter (index=%s).", index)
        return date(index // 4, (index % 4) * 3 + 1, 1)
