from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, List, Optional, Sequence

# Third Party Imports.
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

# First Party Imports.
from gui.theme import Theme
from models.pricing.evolution.results.priced_product import PricedProduct


class ServicePicker(QToolButton):
    """A drop-down of checkable priced services, with a search box, to draw one or several services at once.

    Attributes:
        LIST_HEIGHT (ClassVar[int]): The height of the drop-down list, in pixels.
        LIST_WIDTH (ClassVar[int]): The width of the drop-down list, in pixels (long names with their provider).
        changed (pyqtSignal): Emitted when the picked services change.
        theme (Theme): The application theme (the provider names).
        search_box (QLineEdit): Narrows the list to the services whose name or provider contains a text.
        services (QListWidget): The checkable services, by provider and name.
        clear_button (QPushButton): Unchecks every service.
        logger (Logger): The picker logger.

    Notes:
        The services offered change with the providers and the category picked: a service still offered keeps its
        check. The drop-down stays open while services are checked.
    """

    LIST_HEIGHT: ClassVar[int] = 380
    LIST_WIDTH: ClassVar[int] = 420

    changed = pyqtSignal()

    def __init__(self, theme: Theme, logger: Optional[Logger] = None) -> None:
        """Build the picker, without service.

        Args:
            theme (Theme): The application theme.
            logger (Optional[Logger]): The picker logger.
        """
        super().__init__()
        self.logger = logger if logger else getLogger(__name__)
        self.theme = theme
        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText("Search a service or a provider")
        self.search_box.setClearButtonEnabled(True)
        self.services = QListWidget()
        self.services.setMinimumHeight(self.LIST_HEIGHT)
        self.services.setMinimumWidth(self.LIST_WIDTH)
        self.clear_button = QPushButton("None")
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.addWidget(self.search_box)
        layout.addWidget(self.services, 1)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.clear_button)
        layout.addLayout(buttons)
        menu = QMenu(self)
        action = QWidgetAction(menu)
        action.setDefaultWidget(panel)
        menu.addAction(action)
        self.setMenu(menu)
        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.search_box.textChanged.connect(self._on_search)
        self.services.itemChanged.connect(self._on_item_changed)
        self.clear_button.clicked.connect(lambda: self.set_picked([]))
        self._update_text()
        self.logger.debug("Service picker built.")

    ############################
    # Internal Helpers Methods #
    ############################

    def _items(self) -> List[QListWidgetItem]:
        """Get the items of the list.

        Returns:
            List[QListWidgetItem]: The items, in their order.
        """
        return [item for row in range(self.services.count()) if (item := self.services.item(row)) is not None]

    def _update_text(self) -> None:
        """Show what is picked on the button."""
        picked = [item for item in self._items() if item.checkState() == Qt.CheckState.Checked]
        if not picked:
            text = "No service" if self.services.count() else "No priced service"
        elif len(picked) == 1:
            text = picked[0].text()[:48]
        else:
            text = f"{len(picked)} services"
        self.setText(f"{text}  ▾")

    def _on_search(self, text: str) -> None:
        """Show only the services matching a text.

        Args:
            text (str): The text searched, case ignored.
        """
        wanted = text.strip().lower()
        for item in self._items():
            item.setHidden(bool(wanted) and wanted not in item.text().lower())
        self.logger.debug("Services searched for %r.", wanted)

    def _on_item_changed(self, item: QListWidgetItem) -> None:
        """Show the new pick, and tell it.

        Args:
            item (QListWidgetItem): The service checked or unchecked.
        """
        self.logger.debug("Service %s %s.", item.text(), "picked" if item.checkState() else "dropped")
        self._update_text()
        self.changed.emit()

    ############################
    # Publicly Exposed Methods #
    ############################

    def picked(self) -> List[int]:
        """Get the services picked.

        Returns:
            List[int]: Their catalogue products, in the order of the list.
        """
        return [
            int(item.data(Qt.ItemDataRole.UserRole))
            for item in self._items()
            if item.checkState() == Qt.CheckState.Checked
        ]

    def set_picked(self, ids: Sequence[int]) -> None:
        """Check some services only, telling once.

        Args:
            ids (Sequence[int]): The services to check, the others being unchecked.
        """
        chosen = set(ids)
        self.services.blockSignals(True)
        for item in self._items():
            checked = item.data(Qt.ItemDataRole.UserRole) in chosen
            item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
        self.services.blockSignals(False)
        self._update_text()
        self.logger.debug("%d services picked.", len(chosen))
        self.changed.emit()

    def set_services(self, products: Sequence[PricedProduct]) -> None:
        """Offer some services, those still offered keeping their check.

        Args:
            products (Sequence[PricedProduct]): The services offered, by provider and name.
        """
        kept = set(self.picked())
        self.services.blockSignals(True)
        self.services.clear()
        for product in products:
            item = QListWidgetItem(f"{self.theme.provider_label(product.provider)} · {product.name}")
            item.setData(Qt.ItemDataRole.UserRole, product.id)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if product.id in kept else Qt.CheckState.Unchecked)
            self.services.addItem(item)
        self.services.blockSignals(False)
        self._on_search(self.search_box.text())
        self._update_text()
        self.logger.info("%d services offered, %d picked.", len(products), len(self.picked()))
        if kept != set(self.picked()):
            self.changed.emit()
