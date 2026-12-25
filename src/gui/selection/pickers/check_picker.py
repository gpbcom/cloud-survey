from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Sequence

# Third Party Imports.
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLineEdit, QMenu, QPushButton, QToolButton, QVBoxLayout, QWidget, QWidgetAction

# First Party Imports.
from gui.selection.pickers.value_checklist import ValueChecklist


class CheckPicker(QToolButton):
    """A drop-down of checkable values with a search box, to pick one or several values at once.

    Attributes:
        LIST_HEIGHT (ClassVar[int]): The height of the drop-down list, in pixels.
        LIST_WIDTH (ClassVar[int]): The width of the drop-down list, in pixels (long labels).
        changed (pyqtSignal): Emitted when the picked values change.
        opening (pyqtSignal): Emitted when the drop-down is about to open (a picker may fill it then).
        noun (str): What a value is, e.g. `service` (the button reads `3 services`).
        none_text (str): The button text when nothing is picked.
        empty_text (str): The button text when no value is offered.
        search_box (QLineEdit): Narrows the list to the values whose label contains a text.
        values (ValueChecklist): The checkable values.
        clear_button (QPushButton): Unchecks every value.
        logger (Logger): The picker logger.

    Notes:
        The values offered may change: a value still offered keeps its check.
        The drop-down stays open while values are checked.
    """

    LIST_HEIGHT: ClassVar[int] = 380
    LIST_WIDTH: ClassVar[int] = 420

    changed = pyqtSignal()
    opening = pyqtSignal()

    def __init__(
        self, noun: str, none_text: str, empty_text: str, search: str, logger: Optional[Logger] = None
    ) -> None:
        """Build the picker, without value.

        Args:
            noun (str): What a value is, e.g. `service`.
            none_text (str): The button text when nothing is picked.
            empty_text (str): The button text when no value is offered.
            search (str): The placeholder of the search box.
            logger (Optional[Logger]): The picker logger.
        """
        super().__init__()
        self.logger = logger if logger else getLogger(__name__)
        self.noun = noun
        self.none_text = none_text
        self.empty_text = empty_text
        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText(search)
        self.search_box.setClearButtonEnabled(True)
        self.values = ValueChecklist({}, self.logger)
        self.values.setMaximumHeight(self.LIST_HEIGHT)
        self.values.setMinimumHeight(self.LIST_HEIGHT)
        self.values.setMinimumWidth(self.LIST_WIDTH)
        self.clear_button = QPushButton("None")
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.addWidget(self.search_box)
        layout.addWidget(self.values, 1)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.clear_button)
        layout.addLayout(buttons)
        menu = QMenu(self)
        action = QWidgetAction(menu)
        action.setDefaultWidget(panel)
        menu.addAction(action)
        menu.aboutToShow.connect(self.opening)
        self.setMenu(menu)
        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.search_box.textChanged.connect(self.values.set_hidden)
        self.values.changed.connect(self._on_changed)
        self.clear_button.clicked.connect(lambda: self.set_picked([]))
        self._update_text()
        self.logger.debug("%s picker built.", noun.capitalize())

    ############################
    # Internal Helpers Methods #
    ############################

    def _picked(self) -> List[str]:
        """Get the values picked.

        Returns:
            List[str]: The values, in the order of the list.
        """
        return self.values.checked()

    def _labels(self) -> Dict[str, str]:
        """Get the label of each value offered.

        Returns:
            Dict[str, str]: The labels, by value, in display order.
        """
        return {
            str(item.data(Qt.ItemDataRole.UserRole)): item.text()
            for row in range(self.values.count())
            if (item := self.values.item(row)) is not None
        }

    def _update_text(self) -> None:
        """Show what is picked on the button."""
        picked = self._picked()
        labels = {value: label for value, label in self._labels().items() if value in picked}
        if not picked:
            text = self.none_text if self.values.count() else self.empty_text
        elif len(picked) == 1:
            text = next(iter(labels.values()), picked[0])[:48]
        else:
            text = f"{len(picked)} {self.noun}s"
        self.setText(f"{text}  ▾")

    def _on_changed(self) -> None:
        """Show the new pick, and tell it."""
        self._update_text()
        self.changed.emit()

    ############################
    # Publicly Exposed Methods #
    ############################

    def picked(self) -> List[str]:
        """Get the values picked.

        Returns:
            List[str]: The values, in the order of the list.
        """
        return self._picked()

    def set_picked(self, values: Sequence[str]) -> None:
        """Check some values only, telling once.

        Args:
            values (Sequence[str]): The values to check, the others being unchecked.
        """
        self.values.set_checked(values)
        self.logger.debug("%d %ss picked.", len(values), self.noun)

    def set_values(self, labels: Dict[str, str]) -> None:
        """Offer some values, those still offered keeping their check, telling when the pick changed.

        Args:
            labels (Dict[str, str]): The label of each value, in display order.
        """
        kept = self.picked()
        self.values.set_values(labels)
        self.values.set_hidden(self.search_box.text())
        self._update_text()
        self.logger.info("%d %ss offered, %d picked.", len(labels), self.noun, len(self.picked()))
        if kept != self.picked():
            self.changed.emit()
