from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import Optional

# Third Party Imports.
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QToolButton, QVBoxLayout, QWidget


class CollapsibleBar(QWidget):
    """Controls that fold into a one-line summary, so that the chart under them takes the space.

    Attributes:
        toggled (pyqtSignal): Emitted with whether the bar is collapsed, on each fold or unfold.
        title (str): What the controls are.
        content (QWidget): The controls.
        toggle (QToolButton): Folds or unfolds the controls (▸ folded, ▾ unfolded).
        summary (QLabel): What the controls are set to, shown while folded.
        tools (QHBoxLayout): The widgets always shown at the right of the header.
        logger (Logger): The bar logger.
    """

    toggled = pyqtSignal(bool)

    def __init__(self, title: str, content: QWidget, collapsed: bool = False, logger: Optional[Logger] = None) -> None:
        """Build the bar.

        Args:
            title (str): What the controls are.
            content (QWidget): The controls.
            collapsed (bool): Whether the bar starts folded.
            logger (Optional[Logger]): The bar logger.
        """
        super().__init__()
        self.logger = logger if logger else getLogger(__name__)
        self.title, self.content = title, content
        self.toggle = QToolButton()
        self.toggle.setObjectName("sectionToggle")
        self.toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.toggle.setToolTip("Fold the controls into one line (the chart takes the space), or unfold them")
        self.summary = QLabel()
        self.summary.setObjectName("muted")
        self.summary.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.tools = QHBoxLayout()
        self.tools.setSpacing(4)
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.addWidget(self.toggle)
        header.addWidget(self.summary, 1)
        header.addLayout(self.tools)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addLayout(header)
        layout.addWidget(content)
        self.toggle.clicked.connect(lambda: self.set_collapsed(not self.is_collapsed()))
        self.set_collapsed(collapsed)
        self.logger.debug("Collapsible bar %r built (%s).", title, "folded" if collapsed else "unfolded")

    ############################
    # Publicly Exposed Methods #
    ############################

    def add_tool(self, widget: QWidget) -> None:
        """Add a widget always shown at the right of the header.

        Args:
            widget (QWidget): The widget.
        """
        self.tools.addWidget(widget)

    def set_summary(self, text: str) -> None:
        """Say what the controls are set to (shown while folded, in the tooltip always).

        Args:
            text (str): The summary.
        """
        self.summary.setText(text)
        self.summary.setToolTip(text)

    def set_collapsed(self, collapsed: bool) -> None:
        """Fold or unfold the controls.

        Args:
            collapsed (bool): Whether they are folded.
        """
        self.content.setVisible(not collapsed)
        self.summary.setVisible(collapsed)
        self.toggle.setText(f"{'▸' if collapsed else '▾'} {self.title}")
        self.toggled.emit(collapsed)
        self.logger.debug("Bar %r %s.", self.title, "folded" if collapsed else "unfolded")

    def is_collapsed(self) -> bool:
        """Say whether the controls are folded.

        Returns:
            bool: Whether they are.
        """
        return self.content.isHidden()
