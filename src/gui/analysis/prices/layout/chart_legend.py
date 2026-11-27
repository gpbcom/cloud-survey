from __future__ import annotations

# Standard Library Imports.
import html
from logging import Logger, getLogger
from typing import List, Optional, Sequence, Tuple

# Third Party Imports.
from PyQt6.QtWidgets import QLabel, QSizePolicy

type LegendEntry = Tuple[str, str]


class ChartLegend(QLabel):
    """The legend of a chart drawing no legend of its own (bars, coefficients): a swatch and a label per colour.

    Attributes:
        entries (List[LegendEntry]): The colour and label of each entry shown.
        logger (Logger): The legend logger.

    Notes:
        The entries wrap over as many lines as the width needs, under the chart.
    """

    def __init__(self, logger: Optional[Logger] = None) -> None:
        """Build an empty legend.

        Args:
            logger (Optional[Logger]): The legend logger.
        """
        super().__init__()
        self.logger = logger if logger else getLogger(__name__)
        self.entries: List[LegendEntry] = []
        self.setWordWrap(True)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.logger.debug("Chart legend built.")

    ############################
    # Publicly Exposed Methods #
    ############################

    def set_entries(self, entries: Sequence[LegendEntry]) -> None:
        """Show entries, each colour once.

        Args:
            entries (Sequence[LegendEntry]): The colour and label of each entry.
        """
        seen: List[str] = []
        self.entries = []
        for color, label in entries:
            if (color, label) in self.entries or label in seen:
                continue
            seen.append(label)
            self.entries.append((color, label))
        self.setText(
            "&nbsp;&nbsp; ".join(
                f"<span style='color:{color}'>■</span>&nbsp;{html.escape(label)}" for color, label in self.entries
            )
        )
        self.setVisible(bool(self.entries))
        self.logger.debug("Chart legend: %d entries.", len(self.entries))
