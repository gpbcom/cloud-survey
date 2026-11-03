from __future__ import annotations

# Standard Library Imports.
import html
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Tuple

# Third Party Imports.
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QResizeEvent
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

# First Party Imports.
from gui.theme import Theme
from models.overview.enums import FindingTone

type OverviewTile = Tuple[str, str, str]
type OverviewFinding = Tuple[str, str, FindingTone]
type OverviewContent = Tuple[List[OverviewTile], List[OverviewFinding]]


class OverviewBoard(QWidget):
    """The overview of an analysis: its headline figures as tiles, then its findings in plain sentences.

    Attributes:
        EMPTY (ClassVar[str]): What the board says before a run.
        TONE_MARKS (ClassVar[Dict[FindingTone, str]]): The mark before a finding of each tone.
        MIN_HEIGHT (ClassVar[int]): The smallest height of the board without findings, in pixels (with findings it is
            as tall as they are).
        MAX_FINDINGS_HEIGHT (ClassVar[int]): The tallest list of findings, in pixels: beyond, it scrolls.
        view_requested (pyqtSignal): Emitted with the key of the view a finding links to, when its link is clicked.
        theme (Theme): The application theme.
        tiles_row (QHBoxLayout): The tiles of the headline figures.
        findings_box (QVBoxLayout): The findings, one label each.
        content (QWidget): The findings and the message.
        findings_area (QScrollArea): Scrolls the findings beyond `MAX_FINDINGS_HEIGHT`.
        message (QLabel): What the board says without findings (before a run, after an error).
        tiles (List[QFrame]): The tiles shown.
        findings (List[QLabel]): The findings shown.
        sentences (List[str]): The sentence of each finding shown, in plain text.
        links (List[str]): The view each finding shown links to, empty for none.
        logger (Logger): The board logger.

    Notes:
        - A tile is a value, its caption and its explanation (tooltip), e.g. `0.62`, `R²`.
        - A finding is one sentence built from the results (never a claim the results do not hold), coloured by its
          tone, with a "details" link to the view showing its numbers.
        - The list of findings is as tall as they are up to `MAX_FINDINGS_HEIGHT`, then it scrolls: the board never
          makes its card taller than the screen.
    """

    EMPTY: ClassVar[str] = "Run the analysis to see its findings."
    TONE_MARKS: ClassVar[Dict[FindingTone, str]] = {
        FindingTone.NEUTRAL: "•",
        FindingTone.POSITIVE: "▲",
        FindingTone.WARNING: "⚠",
    }
    MIN_HEIGHT: ClassVar[int] = 260
    MAX_FINDINGS_HEIGHT: ClassVar[int] = 330

    view_requested = pyqtSignal(str)

    def __init__(self, theme: Theme, logger: Optional[Logger] = None) -> None:
        """Build an empty board.

        Args:
            theme (Theme): The application theme.
            logger (Optional[Logger]): The board logger.
        """
        super().__init__()
        self.logger = logger if logger else getLogger(__name__)
        self.theme = theme
        self.tiles: List[QFrame] = []
        self.findings: List[QLabel] = []
        self.sentences: List[str] = []
        self.links: List[str] = []
        self.tiles_row = QHBoxLayout()
        self.tiles_row.setSpacing(10)
        self.message = QLabel(self.EMPTY)
        self.message.setObjectName("muted")
        self.message.setWordWrap(True)
        self.content = QWidget()
        self.findings_box = QVBoxLayout(self.content)
        self.findings_box.setContentsMargins(0, 0, 0, 0)
        self.findings_box.setSpacing(6)
        self.findings_box.addWidget(self.message)
        self.findings_box.addStretch(1)
        self.findings_area = QScrollArea()
        self.findings_area.setWidget(self.content)
        self.findings_area.setWidgetResizable(True)
        self.findings_area.setFrameShape(QFrame.Shape.NoFrame)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(12)
        layout.addLayout(self.tiles_row)
        layout.addWidget(self.findings_area, 1)
        layout.addStretch(1)
        self.setMinimumHeight(self.MIN_HEIGHT)
        self.logger.debug("Overview board built.")

    ############################
    # Internal Helpers Methods #
    ############################

    def _tile(self, value: str, caption: str, tooltip: str) -> QFrame:
        """Build the tile of a headline figure.

        Args:
            value (str): The figure.
            caption (str): What it is.
            tooltip (str): How it is computed.

        Returns:
            QFrame: The tile.
        """
        tile = QFrame()
        tile.setObjectName("card")
        tile.setToolTip(tooltip)
        layout = QVBoxLayout(tile)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(2)
        figure = QLabel(value)
        figure.setStyleSheet(f"font-size: 20px; font-weight: 600; color: {self.theme.TEXT}; background: transparent;")
        label = QLabel(caption)
        label.setObjectName("muted")
        label.setWordWrap(True)
        layout.addWidget(figure)
        layout.addWidget(label)
        return tile

    def _color(self, tone: FindingTone) -> str:
        """Get the colour of the mark of a finding.

        Args:
            tone (FindingTone): The tone of the finding.

        Returns:
            str: The colour, `#rrggbb`.
        """
        match tone:
            case FindingTone.POSITIVE:
                return self.theme.DRIVER_POSITIVE
            case FindingTone.WARNING:
                return self.theme.WARNING
            case _:
                return self.theme.TEXT_MUTED

    def _finding(self, text: str, view: str, tone: FindingTone) -> QLabel:
        """Build the label of a finding.

        Args:
            text (str): The sentence.
            view (str): The key of the view showing its numbers, empty for none.
            tone (FindingTone): How it reads.

        Returns:
            QLabel: The finding, its mark coloured, with a "details" link when it has a view.
        """
        link = f' &nbsp;<a href="{html.escape(view)}">details &rsaquo;</a>' if view else ""
        mark = f'<span style="color:{self._color(tone)}">{self.TONE_MARKS[tone]}</span>'
        label = QLabel(f"<qt>{mark}&nbsp; {html.escape(text)}{link}</qt>")
        label.setWordWrap(True)
        label.setTextFormat(Qt.TextFormat.RichText)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        label.linkActivated.connect(self._on_link)
        return label

    def _on_link(self, view: str) -> None:
        """Ask for the view of a finding.

        Args:
            view (str): The key of the view.
        """
        self.logger.info("Overview finding opens the view %s.", view)
        self.view_requested.emit(view)

    def _fit(self) -> None:
        """Make the list of findings as tall as they are, up to `MAX_FINDINGS_HEIGHT` (beyond, it scrolls)."""
        self.findings_box.activate()
        viewport = self.findings_area.viewport()
        width = viewport.width() if viewport is not None else 0
        wrapped = self.content.heightForWidth(width) if width > 0 and self.content.hasHeightForWidth() else -1
        needed = wrapped if wrapped > 0 else self.content.sizeHint().height()
        self.findings_area.setMinimumHeight(min(needed, self.MAX_FINDINGS_HEIGHT))
        self.findings_area.setMaximumHeight(min(needed, self.MAX_FINDINGS_HEIGHT))
        layout = self.layout()
        shown = layout.minimumSize().height() if layout is not None else 0
        self.setMinimumHeight(shown if self.findings else max(self.MIN_HEIGHT, shown))
        if needed > self.MAX_FINDINGS_HEIGHT:
            self.logger.debug("Overview findings need %d px: they scroll beyond %d.", needed, self.MAX_FINDINGS_HEIGHT)

    def _clear(self) -> None:
        """Remove the tiles and the findings."""
        for tile in self.tiles:
            self.tiles_row.removeWidget(tile)
            tile.deleteLater()
        for finding in self.findings:
            self.findings_box.removeWidget(finding)
            finding.deleteLater()
        self.tiles, self.findings, self.sentences, self.links = [], [], [], []

    ############################
    # Publicly Exposed Methods #
    ############################
    def resizeEvent(self, event: Optional[QResizeEvent]) -> None:
        """Fit the list of findings again once the board is resized: their wrapping follows the width (Qt override).

        Args:
            event (Optional[QResizeEvent]): The resize event.
        """
        super().resizeEvent(event)
        if self.findings:
            self._fit()

    def set_content(self, content: OverviewContent) -> None:
        """Show the headline figures and the findings of a run.

        Args:
            content (OverviewContent): The tiles and the findings.
        """
        self._clear()
        tiles, findings = content
        for value, caption, tooltip in tiles:
            tile = self._tile(value, caption, tooltip)
            self.tiles.append(tile)
            self.tiles_row.addWidget(tile)
        for index, (text, view, tone) in enumerate(findings):
            label = self._finding(text, view, tone)
            self.findings.append(label)
            self.sentences.append(text)
            self.links.append(view)
            self.findings_box.insertWidget(index, label)
        self.message.setVisible(not findings)
        self._fit()
        if not findings:
            self.logger.warning("Overview without findings: %d tiles.", len(tiles))
        self.logger.debug("Overview shows %d tiles and %d findings.", len(tiles), len(findings))

    def set_message(self, message: str) -> None:
        """Show a message instead of the findings (before a run, after an error).

        Args:
            message (str): The message.
        """
        self._clear()
        self.message.setText(message)
        self.message.setVisible(True)
        self._fit()
        self.logger.debug("Overview message: %s", message)

    def texts(self) -> List[str]:
        """Get the sentences shown (tests).

        Returns:
            List[str]: The sentence of each finding, in plain text.
        """
        return list(self.sentences)
