from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, Optional

# Third Party Imports.
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QSpinBox

# First Party Imports.
from gui.charts.sections.chart_state_store import ChartStateStore


class RowLimitBox(QSpinBox):
    """How many rows a ranked chart shows: the top N, or every row, remembered per chart.

    Attributes:
        MAXIMUM (ClassVar[int]): The largest number of rows that can be typed.
        STEP (ClassVar[int]): The rows added or removed by one arrow step.
        limit_changed (pyqtSignal): Emitted with the number of rows to show, `None` for every row.
        key (str): The chart key, remembering the number of rows.
        store (ChartStateStore): The store of the chart states.
        logger (Logger): The box logger.

    Notes:
        0, shown as "All", is every row. The box sits in
        the header of the chart card, and in the header of the
        chart window while the chart is widened.
    """

    MAXIMUM: ClassVar[int] = 999
    STEP: ClassVar[int] = 5

    limit_changed = pyqtSignal(object)

    def __init__(self, key: str, store: ChartStateStore, logger: Optional[Logger] = None) -> None:
        """Build the box, set to the number of rows the chart showed last.

        Args:
            key (str): The chart key.
            store (ChartStateStore): The store of the chart states.
            logger (Optional[Logger]): The box logger.
        """
        super().__init__()
        self.logger = logger if logger else getLogger(__name__)
        self.key, self.store = key, store
        self.setObjectName("chartTool")
        self.setRange(0, self.MAXIMUM)
        self.setSingleStep(self.STEP)
        self.setPrefix("Top ")
        self.setSpecialValueText("All rows")
        self.setToolTip("How many rows the chart shows, the largest first (0: all of them)")
        self.setAccessibleName("Rows shown")
        self.setValue(store.row_limit(key) or 0)
        self.valueChanged.connect(self._on_value_changed)
        self.logger.debug("Row limit box of the chart %s built: %s rows.", key, self.value() or "all")

    ############################
    # Internal Helpers Methods #
    ############################

    def _on_value_changed(self, value: int) -> None:
        """Remember the number of rows and tell the chart.

        Args:
            value (int): The number of rows, 0 for every row.
        """
        limit = value or None
        self.store.set_row_limit(self.key, limit)
        self.logger.info("Chart %s shows %s rows.", self.key, value or "all its")
        self.limit_changed.emit(limit)

    ############################
    # Publicly Exposed Methods #
    ############################

    def limit(self) -> Optional[int]:
        """Get the number of rows to show.

        Returns:
            Optional[int]: The number of rows, `None` for every row.
        """
        return self.value() or None
