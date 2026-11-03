from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import List, Optional, Tuple

# Third Party Imports.
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QStackedWidget, QVBoxLayout, QWidget

# First Party Imports.
from gui.analysis.evolution.evolution_card import EvolutionCard
from gui.charts.sections.chart_state_store import ChartStateStore

type ResultsView = Tuple[str, str, QWidget, Optional[QWidget], str]


class ResultsCard(QWidget):
    """The body of the card of an analysis: its controls on top, then a tab per view of its results.

    Attributes:
        subtitle_changed (pyqtSignal): Emitted with what the view shown draws, when it changes.
        controls (QWidget): The controls of the analysis (run button, pickers, status), always in view.
        views (EvolutionCard): The views of the results, one shown at a time (remembered).
        logger (Logger): The card logger.

    Notes:
        - The controls stay in view whichever result is shown: the analysis is run and read in the same card.
        - The card is as tall as the view shown needs (`EvolutionCard`), so that it fits on the screen.
    """

    subtitle_changed = pyqtSignal(str)

    def __init__(self, key: str, store: ChartStateStore, controls: QWidget, logger: Optional[Logger] = None) -> None:
        """Build the card, without view.

        Args:
            key (str): The card key, remembering the view shown.
            store (ChartStateStore): The store of the chart states.
            controls (QWidget): The controls of the analysis.
            logger (Optional[Logger]): The card logger.
        """
        super().__init__()
        self.logger = logger if logger else getLogger(__name__)
        self.controls = controls
        self.views = EvolutionCard(key, store)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(controls)
        layout.addWidget(self.views, 1)
        self.views.subtitle_changed.connect(self.subtitle_changed)
        self.logger.debug("Results card %s built.", key)

    ############################
    # Publicly Exposed Methods #
    ############################

    def add_view(
        self, key: str, title: str, body: QWidget, tools: Optional[QWidget] = None, subtitle: str = ""
    ) -> None:
        """Add a view of the results, after the others.

        Args:
            key (str): The view key, unique in the card.
            title (str): Its tab title.
            body (QWidget): The view.
            tools (Optional[QWidget]): Its header tools, if any.
            subtitle (str): What it shows.
        """
        self.views.add_view(key, title, body, tools, subtitle)

    def add_views(self, views: List[ResultsView]) -> None:
        """Add views of the results, after the others.

        Args:
            views (List[ResultsView]): The key, tab title, body, header tools and subtitle of each view.
        """
        for key, title, body, tools, subtitle in views:
            self.add_view(key, title, body, tools, subtitle)
        self.logger.debug("%d views added to the results card.", len(views))

    def tools(self) -> QStackedWidget:
        """Get the header tools of the views, those of the view shown (for the card header).

        Returns:
            QStackedWidget: The tools stack.
        """
        return self.views.tools

    def select(self, key: str) -> None:
        """Show a view.

        Args:
            key (str): The view key.
        """
        if key not in self.views.view_keys:
            self.logger.warning("The results card has no view %s.", key)
            return
        self.views.select(key)

    def restore(self) -> None:
        """Show the view shown last, the first one by default."""
        self.views.restore()

    def view_keys(self) -> List[str]:
        """Get the key of each view.

        Returns:
            List[str]: The keys, in tab order.
        """
        return self.views.keys()

    def titles(self) -> List[str]:
        """Get the title of each view.

        Returns:
            List[str]: The tab titles, in tab order.
        """
        return self.views.titles()

    def current_key(self) -> str:
        """Get the key of the view shown.

        Returns:
            str: The key, empty without view.
        """
        return self.views.current_key()

    def body_of(self, key: str) -> QWidget:
        """Get the body of a view.

        Args:
            key (str): The view key.

        Returns:
            QWidget: The view.
        """
        return self.views.body_of(key)

    def subtitle(self) -> str:
        """Get what the view shown shows.

        Returns:
            str: Its subtitle.
        """
        return self.views.subtitle()
