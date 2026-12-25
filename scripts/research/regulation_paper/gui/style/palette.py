from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, Dict, Optional

# Third Party Imports.
from PyQt6.QtGui import QColor

# First Party Imports.
from scripts.research.regulation_paper.models.enums import Verdict


class VerdictPalette:
    """The colour of each verdict, and the badges drawn with it.

    Attributes:
        COLORS (ClassVar[Dict[Verdict, str]]): The colour of each verdict: green to red, grey when untestable.
        logger (Logger): The palette logger.
    """

    COLORS: ClassVar[Dict[Verdict, str]] = {
        Verdict.SUPPORTED: "#3fb950",
        Verdict.PARTLY_SUPPORTED: "#a3d977",
        Verdict.NOT_CONFIRMED: "#e3b341",
        Verdict.CONTRADICTED: "#f85149",
        Verdict.NOT_TESTABLE: "#8b949e",
        Verdict.PENDING: "#58a6ff",
    }

    def __init__(self, logger: Optional[Logger] = None) -> None:
        """Initialize the palette.

        Args:
            logger (Optional[Logger]): The palette logger.
        """
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Publicly Exposed Methods #
    ############################

    def color(self, verdict: Verdict) -> QColor:
        """Get the colour of a verdict.

        Args:
            verdict (Verdict): The verdict.

        Returns:
            QColor: Its colour.
        """
        self.logger.info("Get the colour of a verdict (verdict=%s).", verdict)
        return QColor(self.COLORS[verdict])

    def badge(self, verdict: Verdict, size: int = 12) -> str:
        """Get the stylesheet of a verdict badge: its colour on a tint of it, rounded.

        Args:
            verdict (Verdict): The verdict.
            size (int): The text size, in pixels.

        Returns:
            str: The Qt stylesheet of a `QLabel`.
        """
        self.logger.info(
            "Get the stylesheet of a verdict badge: its colour on a tint of it, rounded (verdict=%s, size=%s).",
            verdict,
            size,
        )
        color = self.COLORS[verdict]
        tint = QColor(color)
        tint.setAlpha(46)
        background = f"rgba({tint.red()}, {tint.green()}, {tint.blue()}, {tint.alpha()})"
        return (
            f"QLabel {{ color: {color}; background-color: {background}; border: 1px solid {color}; "
            f"border-radius: 10px; padding: 2px 10px; font-weight: 600; font-size: {size}px; }}"
        )
