from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, Optional, Tuple

# Third Party Imports.
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import QDialog, QHBoxLayout, QLabel, QToolButton, QVBoxLayout, QWidget


class ChartWindow(QDialog):
    """A window showing a chart (or a diagram) widened, out of its card, until it is closed.

    Attributes:
        SCREEN_SHARE (ClassVar[float]): The share of the screen the window takes when it opens.
        MARGINS (ClassVar[Tuple[int, int, int, int]]): The margins around the header and the chart (none focused).
        closed (pyqtSignal): Emitted once the window is closed (its chart goes back to its card).
        body (QWidget): The chart shown.
        tools (Optional[QWidget]): The header tools of the chart (ready-made charts, export, rows shown), `None` for
            none.
        title_label (QLabel): The title of the chart.
        close_button (QToolButton): Closes the window (as Escape does).
        logger (Logger): The window logger.

    Notes:
        - The chart itself moves into the window (its data, zoom and tooltips kept) with its header tools, and back
          into its card once the window is closed by its × button, by Escape or by the title bar.
        - The chart is anchored at the top: a chart capped at its rows (a few bars) leaves the room below it empty
          rather than floating in the middle of the window.
    """

    SCREEN_SHARE: ClassVar[float] = 0.92
    MARGINS: ClassVar[Tuple[int, int, int, int]] = (12, 10, 12, 12)

    closed = pyqtSignal()

    def __init__(
        self, title: str, body: QWidget, tools: Optional[QWidget] = None, logger: Optional[Logger] = None
    ) -> None:
        """Build the window around a chart.

        Args:
            title (str): The title of the chart.
            body (QWidget): The chart, taken from its card.
            tools (Optional[QWidget]): The header tools of the chart, taken from its card, `None` for none.
            logger (Optional[Logger]): The window logger.
        """
        super().__init__()
        self.logger = logger if logger else getLogger(__name__)
        self.body, self.tools = body, tools
        self.setWindowTitle(title)
        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.WindowTitleHint
            | Qt.WindowType.WindowMinMaxButtonsHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        self.setModal(False)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("title")
        self.close_button = QToolButton()
        self.close_button.setText("✕")
        self.close_button.setToolTip("Close the window (Esc): the chart goes back to its card")
        self.close_button.setAccessibleName("Close")
        header = QHBoxLayout()
        header.addWidget(self.title_label)
        header.addStretch(1)
        if tools is not None:
            header.addWidget(tools)
            tools.show()
        header.addWidget(self.close_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*self.MARGINS)
        layout.setSpacing(8)
        layout.addLayout(header)
        layout.addWidget(body, 1)
        # Takes the room a capped chart leaves: the chart stays at the top, a growing chart still fills the window.
        layout.addStretch(0)
        body.show()
        self.close_button.clicked.connect(self.reject)
        self.finished.connect(self._on_finished)
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry()
            self.resize(int(area.width() * self.SCREEN_SHARE), int(area.height() * self.SCREEN_SHARE))
        else:
            self.logger.warning("No primary screen: the chart window %r keeps its default size.", title)
        self.logger.debug("Chart %r opened in its own window.", title)

    ############################
    # Internal Helpers Methods #
    ############################

    def _on_finished(self, _: int) -> None:
        """Tell that the window is closed, whichever way.

        Args:
            _ (int): The result of the dialog (unused).
        """
        self.logger.debug("Chart window %r closed.", self.windowTitle())
        self.closed.emit()

    ############################
    # Publicly Exposed Methods #
    ############################

    def set_focused(self, focused: bool) -> None:
        """Show the chart alone (its header and margins hidden), or with its header back.

        Args:
            focused (bool): Whether only the chart is shown (the chart then offers its own way back).
        """
        for widget in (self.title_label, self.close_button, self.tools):
            if widget is not None:
                widget.setVisible(not focused)
        layout = self.layout()
        if layout is not None:
            layout.setContentsMargins(*((0, 0, 0, 0) if focused else self.MARGINS))
        self.logger.debug("Chart window %r %s.", self.windowTitle(), "focused" if focused else "unfocused")

    def release(self) -> QWidget:
        """Give the chart and its header tools back (before they return to its card).

        Returns:
            QWidget: The chart, out of the window layout (its tools, if any, out of the header).
        """
        layout = self.layout()
        if layout is not None:
            layout.removeWidget(self.body)
            if self.tools is not None:
                layout.removeWidget(self.tools)
        else:
            self.logger.warning("The chart window %r has no layout to release its chart from.", self.windowTitle())
        self.logger.debug("Chart released from the window %r.", self.windowTitle())
        return self.body
