from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import Dict, List, Optional

# Third Party Imports.
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QSizePolicy, QStackedWidget, QTabBar, QVBoxLayout, QWidget

# First Party Imports.
from gui.charts.sections.chart_state_store import ChartStateStore


class EvolutionCard(QWidget):
    """The body of a card holding several views, one shown at a time: a tab per view, the view under it.

    Attributes:
        changed (pyqtSignal): Emitted with the key of the view shown, on each switch.
        subtitle_changed (pyqtSignal): Emitted with what the view shown draws, when it changes.
        key (str): The card key, remembering the view shown.
        store (ChartStateStore): The store of the chart states.
        tabs (QTabBar): A tab per view, titled like the view.
        views (QStackedWidget): The views, the one of the current tab shown.
        tools (QStackedWidget): The header tools of each view, those of the view shown (for the card's header).
        view_keys (List[str]): The key of each view, in tab order.
        bodies (Dict[str, QWidget]): The body of each view.
        view_tools (Dict[str, Optional[QWidget]]): The header tools of each view, `None` for a view without.
        subtitles (Dict[str, str]): What each view draws, shown under the card's title.
        restored (bool): Whether the view shown last was restored: the views shown before (while the views are
            added) are not remembered.
        logger (Logger): The card logger.

    Notes:
        - The views are the widgets themselves (a configurable chart keeps its key, so its saved axes): the card only
          switches between them, and remembers the view shown (`ChartStateStore.view`).
        - The tools stack follows the tabs, so the card's header shows the tools of the view shown only.
        - The card is as tall as the view shown needs, not as its tallest view: the hidden views ignore their height
          (a tall view would stretch a chart past the screen).
    """

    changed = pyqtSignal(str)
    subtitle_changed = pyqtSignal(str)

    def __init__(self, key: str, store: ChartStateStore, logger: Optional[Logger] = None) -> None:
        """Build the card, without view.

        Args:
            key (str): The card key.
            store (ChartStateStore): The store of the chart states.
            logger (Optional[Logger]): The card logger.
        """
        super().__init__()
        self.logger = logger if logger else getLogger(__name__)
        self.key, self.store = key, store
        self.tabs = QTabBar()
        self.tabs.setObjectName("viewTabs")
        self.tabs.setDocumentMode(True)
        self.tabs.setExpanding(False)
        self.tabs.setUsesScrollButtons(True)
        self.views = QStackedWidget()
        self.tools = QStackedWidget()
        self.tools.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Maximum)
        self.view_keys: List[str] = []
        self.bodies: Dict[str, QWidget] = {}
        self.view_tools: Dict[str, Optional[QWidget]] = {}
        self.subtitles: Dict[str, str] = {}
        self.restored = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(self.tabs)
        layout.addWidget(self.views, 1)
        self.tabs.currentChanged.connect(self._on_tab)
        self.logger.debug("Card %s with views built.", key)

    ############################
    # Internal Helpers Methods #
    ############################

    def _on_tab(self, index: int) -> None:
        """Show the view of a tab, its tools and what it draws, and remember it.

        Args:
            index (int): The tab picked.
        """
        if not 0 <= index < len(self.view_keys):
            self.logger.warning("No view at the tab %d of the card %s.", index, self.key)
            return
        view = self.view_keys[index]
        for position, key in enumerate(self.view_keys):
            vertical = QSizePolicy.Policy.Preferred if position == index else QSizePolicy.Policy.Ignored
            self.bodies[key].setSizePolicy(QSizePolicy.Policy.Preferred, vertical)
        self.views.setCurrentIndex(index)
        self.views.updateGeometry()
        self.tools.setCurrentIndex(index)
        if self.restored:
            self.store.set_view(self.key, view)
        self.logger.info("Card %s shows the view %s.", self.key, view)
        self.changed.emit(view)
        self.subtitle_changed.emit(self.subtitles.get(view, ""))

    ############################
    # Publicly Exposed Methods #
    ############################

    def add_view(
        self, key: str, title: str, body: QWidget, tools: Optional[QWidget] = None, subtitle: str = ""
    ) -> None:
        """Add a view, after the others.

        Args:
            key (str): The view key, unique in the card.
            title (str): Its tab title.
            body (QWidget): The view.
            tools (Optional[QWidget]): Its header tools, if any.
            subtitle (str): What it draws.
        """
        if key in self.bodies:
            self.logger.error("The card %s already has a view %s.", self.key, key)
            return
        self.view_keys.append(key)
        self.bodies[key] = body
        self.view_tools[key] = tools
        self.subtitles[key] = subtitle
        self.views.addWidget(body)
        self.tools.addWidget(tools if tools is not None else QWidget())
        self.tabs.addTab(title)
        self.tabs.setTabToolTip(self.tabs.count() - 1, subtitle or title)
        self.logger.debug("View %s added to the card %s.", key, self.key)

    def rename(self, key: str, title: str, subtitle: str = "") -> None:
        """Rename a view (a chart whose axes changed).

        Args:
            key (str): The view key.
            title (str): Its new tab title.
            subtitle (str): What it draws now.
        """
        if key not in self.bodies:
            self.logger.warning("The card %s has no view %s to rename.", self.key, key)
            return
        index = self.view_keys.index(key)
        self.tabs.setTabText(index, title)
        self.tabs.setTabToolTip(index, subtitle or title)
        self.subtitles[key] = subtitle
        if index == self.tabs.currentIndex():
            self.subtitle_changed.emit(subtitle)
        self.logger.debug("View %s of the card %s renamed %r.", key, self.key, title)

    def select(self, key: str) -> None:
        """Show a view.

        Args:
            key (str): The view key.
        """
        if key not in self.bodies:
            self.logger.warning("The card %s has no view %s.", self.key, key)
            return
        index = self.view_keys.index(key)
        if index == self.tabs.currentIndex():
            self._on_tab(index)
        else:
            self.tabs.setCurrentIndex(index)

    def restore(self) -> None:
        """Show the view shown last, the first one by default."""
        remembered = self.store.view(self.key)
        self.restored = True
        if remembered in self.bodies:
            self.select(str(remembered))
        else:
            self.logger.debug("The card %s shows its first view.", self.key)
            self._on_tab(self.tabs.currentIndex())

    def keys(self) -> List[str]:
        """Get the key of each view.

        Returns:
            List[str]: The keys, in tab order.
        """
        return list(self.view_keys)

    def titles(self) -> List[str]:
        """Get the title of each view.

        Returns:
            List[str]: The tab titles, in tab order.
        """
        return [self.tabs.tabText(index) for index in range(self.tabs.count())]

    def current_key(self) -> str:
        """Get the key of the view shown.

        Returns:
            str: The key, empty without view.
        """
        index = self.tabs.currentIndex()
        return self.view_keys[index] if 0 <= index < len(self.view_keys) else ""

    def body_of(self, key: str) -> QWidget:
        """Get the body of a view.

        Args:
            key (str): The view key.

        Returns:
            QWidget: The view.
        """
        return self.bodies[key]

    def tools_of(self, key: str) -> Optional[QWidget]:
        """Get the header tools of a view.

        Args:
            key (str): The view key.

        Returns:
            Optional[QWidget]: Its tools, `None` for a view without.
        """
        return self.view_tools.get(key)

    def subtitle(self) -> str:
        """Get what the view shown draws.

        Returns:
            str: Its subtitle.
        """
        return self.subtitles.get(self.current_key(), "")
