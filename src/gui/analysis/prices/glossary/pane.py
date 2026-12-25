from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, Optional

# Third Party Imports.
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QSplitter,
    QTextBrowser,
    QToolButton,
    QVBoxLayout,
)

# First Party Imports.
from gui.analysis.prices.glossary.definition_html import DefinitionHtml
from gui.theme import Theme
from models.pricing.help.pricing_help import PricingHelp


class GlossaryPane(QFrame):
    """The glossary of the price indicators: their list, and the definition of the one picked.

    Attributes:
        WIDTH (ClassVar[int]): The width of the pane.
        closed (pyqtSignal): Emitted when the pane is closed by its button.
        help (PricingHelp): The definitions.
        writer (DefinitionHtml): Writes a definition as rich text.
        search (QLineEdit): Filters the list by title or text.
        entries (QListWidget): The indicators, by title.
        page (QTextBrowser): The definition of the indicator picked.
        logger (Logger): The pane logger.

    Notes:
        - The pane floats over the right edge of the card (`PricesCard` places it): opening it hides no chart space.
        - Clicking an ⓘ or a table header opens it on that indicator (`show_indicator`).
    """

    WIDTH: ClassVar[int] = 420

    closed = pyqtSignal()

    def __init__(self, theme: Theme, help_texts: PricingHelp, logger: Optional[Logger] = None) -> None:
        """Build the pane, closed.

        Args:
            theme (Theme): The application theme.
            help_texts (PricingHelp): The definitions.
            logger (Optional[Logger]): The pane logger.
        """
        super().__init__()
        self.logger = logger if logger else getLogger(__name__)
        self.setObjectName("glossaryPane")
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setAutoFillBackground(True)
        self.setFixedWidth(self.WIDTH)
        self.help = help_texts
        self.writer = DefinitionHtml(theme, self.logger)
        title = QLabel("<b>Glossary of the price indicators</b>")
        close = QToolButton()
        close.setText("×")
        close.setToolTip("Close the glossary")
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search an indicator…")
        self.search.setClearButtonEnabled(True)
        self.entries = QListWidget()
        for definition in help_texts.indicators:
            item = QListWidgetItem(definition.title)
            item.setData(Qt.ItemDataRole.UserRole, definition.key)
            item.setToolTip(definition.meaning)
            self.entries.addItem(item)
        self.page = QTextBrowser()
        self.page.setOpenExternalLinks(False)
        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(self.entries)
        splitter.addWidget(self.page)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 3)
        header = QHBoxLayout()
        header.addWidget(title, 1)
        header.addWidget(close)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 10)
        layout.addLayout(header)
        layout.addWidget(self.search)
        layout.addWidget(splitter, 1)
        close.clicked.connect(self._close)
        self.search.textChanged.connect(self._filter)
        self.entries.currentItemChanged.connect(self._on_entry)
        if not help_texts.indicators:
            self.logger.warning("The glossary has no indicator definition: check conf/help.yaml.")
            self.page.setHtml("<p>No definition: the help file could not be read.</p>")
        else:
            self.entries.setCurrentRow(0)
        self.hide()
        self.logger.debug("Glossary pane built: %d indicators.", len(help_texts.indicators))

    ############################
    # Internal Helpers Methods #
    ############################

    def _close(self) -> None:
        """Close the pane."""
        self.hide()
        self.closed.emit()
        self.logger.debug("Glossary closed.")

    def _filter(self, text: str) -> None:
        """Show only the indicators whose title, meaning or reading holds a text.

        Args:
            text (str): The text searched (its case ignored).
        """
        wanted = text.strip().lower()
        shown = 0
        for row in range(self.entries.count()):
            item = self.entries.item(row)
            if item is None:
                continue
            definition = self.help.indicator(str(item.data(Qt.ItemDataRole.UserRole)))
            haystack = " ".join((item.text(), definition.meaning, definition.reading)) if definition else item.text()
            hidden = bool(wanted) and wanted not in haystack.lower()
            item.setHidden(hidden)
            shown += 0 if hidden else 1
        self.logger.debug("Glossary filtered on %r: %d indicators shown.", wanted, shown)

    def _on_entry(self, current: Optional[QListWidgetItem], _: Optional[QListWidgetItem]) -> None:
        """Show the definition of the indicator picked.

        Args:
            current (Optional[QListWidgetItem]): The entry picked.
            _ (Optional[QListWidgetItem]): The entry picked before.
        """
        if current is None:
            return
        key = str(current.data(Qt.ItemDataRole.UserRole))
        definition = self.help.indicator(key)
        if definition is None:
            self.logger.warning("The glossary has no definition of %s.", key)
            return
        self.page.setHtml(self.writer.page(definition))

    ############################
    # Publicly Exposed Methods #
    ############################

    def show_indicator(self, key: str, value: Optional[float] = None) -> bool:
        """Open the pane on an indicator.

        Args:
            key (str): The indicator (a `PriceIndicator` value).
            value (Optional[float]): A value to place on its scale, if any.

        Returns:
            bool: Whether the indicator has a definition.
        """
        definition = self.help.indicator(key)
        if definition is None:
            self.logger.info("No glossary entry for %s.", key)
            return False
        self.search.clear()
        for row in range(self.entries.count()):
            item = self.entries.item(row)
            if item is not None and item.data(Qt.ItemDataRole.UserRole) == key:
                self.entries.setCurrentRow(row)
        self.page.setHtml(self.writer.page(definition, value))
        self.show()
        self.raise_()
        self.logger.info("Glossary opened on %s.", key)
        return True
