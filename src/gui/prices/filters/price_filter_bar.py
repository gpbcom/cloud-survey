from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Sequence

# Third Party Imports.
from PyQt6.QtCore import QTimer, pyqtSignal
from PyQt6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QWidget

# First Party Imports.
from gui.prices.rows.price_layouts import PriceLayouts
from storage.mappers.row_store import RowValue


class PriceFilterBar(QWidget):
    """The filters of a price table: a list per column, a value or any, and whether the history is shown.

    Attributes:
        TYPING_DELAY_MS (ClassVar[int]): How long a typed value must stay unchanged before it applies.
        changed (pyqtSignal): Emitted once a filter changed.
        fields (List[str]): The columns filtered, in the order shown.
        boxes (Dict[str, QComboBox]): The list of each column: its first entry is any value.
        history_box (Optional[QCheckBox]): Shows the former rows too (the tables with history only).
        timer (QTimer): Delays a typed value.
        logger (Logger): The bar logger.

    Notes:
        A column taking one of a list of values (provider, unit, model, origin, kind) lists them all. The other
        columns (service, region, profile) take a typed value, matched exactly, and list the values offered by
        `set_choices` (e.g. the regions of the selected service).
    """

    TYPING_DELAY_MS: ClassVar[int] = 400

    changed = pyqtSignal()

    def __init__(self, fields: Sequence[str], history: bool = False, logger: Optional[Logger] = None) -> None:
        """Build the filters, every one on any value.

        Args:
            fields (Sequence[str]): The columns filtered.
            history (bool): Whether the table keeps its former rows (a box shows them).
            logger (Optional[Logger]): The bar logger.
        """
        super().__init__()
        self.logger = logger if logger else getLogger(__name__)
        self.fields = list(fields)
        self.boxes: Dict[str, QComboBox] = {}
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(self.TYPING_DELAY_MS)
        self.timer.timeout.connect(self.changed.emit)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        for field in self.fields:
            box = QComboBox()
            label = field.replace("_", " ")
            box.setToolTip(f"Only the rows of this {label}")
            box.addItem(f"Any {label}", None)
            choices = PriceLayouts.CHOICES.get(field)
            if choices is not None:
                for member in choices:
                    box.addItem(member.value, member.value)
                box.currentIndexChanged.connect(self.changed.emit)
            else:
                box.setEditable(True)
                box.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
                line = box.lineEdit()
                if line is not None:
                    line.setPlaceholderText(f"Any {label}")
                    line.setClearButtonEnabled(True)
                box.setCurrentIndex(-1)
                box.currentTextChanged.connect(self.timer.start)
            self.boxes[field] = box
            layout.addWidget(box, 1)
        self.history_box: Optional[QCheckBox] = None
        if history:
            self.history_box = QCheckBox("History")
            self.history_box.setToolTip("Show the former rows too (closed by a crawl or by hand), muted")
            self.history_box.toggled.connect(self.changed.emit)
            layout.addWidget(self.history_box)
        self.logger.debug("Price filter bar built: %s.", ", ".join(self.fields) or "no filter")

    ############################
    # Internal Helpers Methods #
    ############################

    def _value(self, field: str) -> Optional[str]:
        """Get the value chosen for a column.

        Args:
            field (str): The column.

        Returns:
            Optional[str]: The value, `None` for any value.
        """
        box = self.boxes[field]
        if not box.isEditable():
            data = box.currentData()
            return str(data) if data else None
        text = box.currentText().strip()
        return None if not text or text.startswith("Any ") else text

    ############################
    # Publicly Exposed Methods #
    ############################

    def filters(self) -> Dict[str, List[RowValue]]:
        """Get the filters chosen.

        Returns:
            Dict[str, List[RowValue]]: For each column filtered on a value, that value.
        """
        chosen: Dict[str, List[RowValue]] = {}
        for field in self.fields:
            value = self._value(field)
            if value is not None:
                chosen[field] = [value]
        self.logger.debug("%d of %d price filters chosen.", len(chosen), len(self.fields))
        return chosen

    def current(self) -> bool:
        """Tell whether only the current rows are shown.

        Returns:
            bool: Whether the former rows are left out.
        """
        return self.history_box is None or not self.history_box.isChecked()

    def set_choices(self, field: str, values: Sequence[str]) -> None:
        """Offer values in the list of a typed column, the value typed kept.

        Args:
            field (str): The column.
            values (Sequence[str]): The values offered.
        """
        box = self.boxes.get(field)
        if box is None or not box.isEditable():
            self.logger.warning("The price filter %r takes no offered values.", field)
            return
        typed = box.currentText()
        box.blockSignals(True)
        box.clear()
        box.addItem(f"Any {field.replace('_', ' ')}", None)
        for value in values:
            box.addItem(value, value)
        box.setCurrentIndex(-1)
        box.setEditText(typed)
        box.blockSignals(False)
        self.logger.debug("%d values offered for the price filter %s.", len(values), field)

    def reset(self) -> None:
        """Set every filter back to any value, without telling."""
        for box in self.boxes.values():
            box.blockSignals(True)
            box.setCurrentIndex(-1 if box.isEditable() else 0)
            if box.isEditable():
                box.setEditText("")
            box.blockSignals(False)
        self.timer.stop()
        self.logger.info("Price filters reset: %d filters on any value.", len(self.boxes))
