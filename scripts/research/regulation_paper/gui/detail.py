from __future__ import annotations

# Standard Library Imports.
import html
from logging import Logger, getLogger
from typing import List, Optional, Sequence

# Third Party Imports.
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from scripts.research.regulation_paper.gui.chart import EvidenceChart

# First Party Imports.
from scripts.research.regulation_paper.gui.style.look import StudyTheme
from scripts.research.regulation_paper.gui.style.palette import VerdictPalette
from scripts.research.regulation_paper.models.enums import Verdict
from scripts.research.regulation_paper.models.result.claim_result import ClaimResult


class ClaimDetail(QScrollArea):
    """The result of the claim picked, its conclusion first.

    Attributes:
        theme (StudyTheme): The study's colours and fonts.
        palette_ (VerdictPalette): The verdict colours.
        title (QLabel): The claim's title.
        badge (QLabel): The verdict.
        statement (QLabel): What the paper claims.
        finding (QLabel): The conclusion.
        paper_value (QLabel): The paper's figure.
        observed (QLabel): The data's figure.
        chart_title (QLabel): The title of the chart.
        chart (EvidenceChart): The evidence.
        notes (QLabel): How it was tested, the caveats, the data used and what is missing.
        logger (Logger): The panel logger.

    Notes:
        The verdict and its finding, the paper against the data,
        the evidence chart, then how it was tested and what is
        missing.
    """

    def __init__(
        self,
        theme: StudyTheme,
        palette: VerdictPalette,
        parent: Optional[QWidget] = None,
        logger: Optional[Logger] = None,
    ) -> None:
        """Initialize the panel, empty.

        Args:
            theme (StudyTheme): The study's colours and fonts.
            palette (VerdictPalette): The verdict colours.
            parent (Optional[QWidget]): The parent widget.
            logger (Optional[Logger]): The panel logger.
        """
        super().__init__(parent)
        self.logger = logger if logger else getLogger(__name__)
        self.theme = theme
        self.palette_ = palette
        self.title = self._label(f"font-size: 19px; font-weight: 700; color: {theme.TEXT};")
        self.badge = QLabel()
        self.statement = self._label(f"font-size: 13px; font-style: italic; color: {theme.TEXT_MUTED};")
        self.finding = self._label(f"font-size: 15px; line-height: 140%; color: {theme.TEXT};")
        self.paper_value = self._label(f"font-size: 14px; font-weight: 600; color: {theme.TEXT};")
        self.observed = self._label(f"font-size: 14px; font-weight: 600; color: {theme.TEXT};")
        self.chart_title = self._label(f"font-size: 13px; font-weight: 600; color: {theme.TEXT_MUTED};")
        self.chart = EvidenceChart(theme)
        self.notes = self._label(f"font-size: 13px; color: {theme.TEXT};")
        self.notes.setTextFormat(Qt.TextFormat.RichText)
        self.notes.setOpenExternalLinks(True)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(24, 20, 24, 24)
        layout.setSpacing(14)
        heading = QHBoxLayout()
        heading.addWidget(self.title, 1)
        heading.addWidget(self.badge, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(heading)
        layout.addWidget(self.statement)
        layout.addWidget(self.finding)
        cards = QHBoxLayout()
        cards.setSpacing(12)
        cards.addWidget(self._card("THE PAPER", self.paper_value))
        cards.addWidget(self._card("THE PROJECT'S DATA", self.observed))
        layout.addLayout(cards)
        layout.addWidget(self.chart_title)
        layout.addWidget(self.chart)
        layout.addWidget(self.notes)
        layout.addStretch(1)
        self.setWidget(body)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)

    ############################
    # Internal Helpers Methods #
    ############################

    def _label(self, style: str) -> QLabel:
        """Make a wrapping, selectable label.

        Args:
            style (str): Its CSS declarations.

        Returns:
            QLabel: The label.
        """
        self.logger.debug("Make a wrapping, selectable label (style=%s).", style)
        label = QLabel()
        label.setWordWrap(True)
        label.setStyleSheet(f"QLabel {{ {style} background: transparent; }}")
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        return label

    def _card(self, caption: str, value: QLabel) -> QFrame:
        """Frame a figure under its caption.

        Args:
            caption (str): The caption.
            value (QLabel): The figure.

        Returns:
            QFrame: The card.
        """
        self.logger.debug("Frame a figure under its caption (caption=%s).", caption)
        card = QFrame()
        card.setStyleSheet(
            f"QFrame {{ background-color: {self.theme.SURFACE_ALT}; border: 1px solid {self.theme.BORDER}; "
            "border-radius: 8px; }"
        )
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 10, 14, 12)
        title = QLabel(caption)
        title.setStyleSheet(
            f"QLabel {{ color: {self.theme.TEXT_MUTED}; font-size: 11px; font-weight: 700; letter-spacing: 1px; "
            "border: none; background: transparent; }"
        )
        value.setStyleSheet(
            value.styleSheet().replace("background: transparent;", "background: transparent; border: none;")
        )
        layout.addWidget(title)
        layout.addWidget(value)
        return card

    def _section(self, title: str, lines: Sequence[str]) -> str:
        """Write a section of the notes.

        Args:
            title (str): Its title.
            lines (Sequence[str]): Its lines, written as bullets.

        Returns:
            str: Its HTML, empty without line.
        """
        self.logger.debug("Write a section of the notes (title=%s, lines=%d).", title, len(lines))
        if not lines:
            return ""
        items = "".join(f"<li style='margin-bottom:4px'>{html.escape(line)}</li>" for line in lines)
        return (
            f"<p style='color:{self.theme.TEXT_MUTED}; font-size:11px; font-weight:700; letter-spacing:1px; "
            f"margin:14px 0 4px 0'>{html.escape(title.upper())}</p><ul style='margin:0 0 0 -20px'>{items}</ul>"
        )

    ############################
    # Publicly Exposed Methods #
    ############################

    def show_result(self, result: ClaimResult) -> None:
        """Show the result of a claim.

        Args:
            result (ClaimResult): The result.
        """
        self.logger.info("Show the result of a claim.")
        self.title.setText(result.title)
        self.badge.setText(result.verdict.label)
        self.badge.setStyleSheet(self.palette_.badge(result.verdict, 13))
        source = f" — {result.paper_source}" if result.paper_source else ""
        self.statement.setText(f"“{result.statement}”{source}")
        pending = result.verdict == Verdict.PENDING
        self.finding.setText("The check is running…" if pending else result.finding)
        self.paper_value.setText(result.paper_value or "—")
        self.observed.setText(result.observed or "…")
        self.chart_title.setText(result.chart_title)
        self.chart_title.setVisible(bool(result.chart_title) and bool(result.series or result.bars))
        self.chart.show_result(result)
        missing: List[str] = [result.missing] if result.missing else []
        missing += [f"Where: {where}" for where in result.where]
        self.notes.setText(
            self._section("How it was tested", [result.method] if result.method else [])
            + self._section("Caveats", result.caveats)
            + self._section("Data used", result.sources)
            + self._section("Missing data — where to find it", missing)
        )
