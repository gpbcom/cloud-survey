from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, Optional, Sequence

# Third Party Imports.
from PyQt6 import sip
from PyQt6.QtCore import QEvent, QObject, QPoint, Qt, QTimer
from PyQt6.QtGui import QKeySequence, QResizeEvent, QShortcut, QShowEvent
from PyQt6.QtWidgets import (
    QBoxLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

# First Party Imports.
from analytics.pricing.exception import PricingError
from analytics.pricing.help_loader import PricingHelpLoader
from gui.analysis.cards.results_card import ResultsCard
from gui.analysis.compounding.cards.report_table import ReportTable
from gui.analysis.evolution.prices.price_evolution_panel import PriceEvolutionPanel
from gui.analysis.prices.compare.compare_panel import ComparePanel
from gui.analysis.prices.glossary.glossary_pane import GlossaryPane
from gui.analysis.prices.layout.collapsible_bar import CollapsibleBar
from gui.analysis.pricing.pricing_panel import PricingPanel
from gui.charts.sections.chart_state_store import ChartStateStore
from gui.charts.sections.section.chart_window import ChartWindow
from gui.storage_bridge.storage_loop import StorageLoop
from gui.theme import Theme
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.pricing.enums import CompareControl, PricesMode
from models.pricing.help.pricing_help import PricingHelp


class PricesCard(ResultsCard):
    """The Prices card: every price of the Analysis tab, one mode shown at a time (Compare, Evolution, Indicators).

    Attributes:
        INDICATORS_SUFFIX (ClassVar[str]): The suffix of the key of the Indicators views (their tab remembered).
        GLOSSARY_MARGIN (ClassVar[int]): The margin around the glossary floating over the card.
        HINT (ClassVar[str]): How to read a definition, on the mode bar's row.
        CHART_HEIGHT (ClassVar[int]): The least height of a chart, on a screen too short to fit the card.
        EXIT_TEXT (ClassVar[str]): The floating button bringing the rows back.
        viewport (Optional[QWidget]): The visible part of the scrolled column holding the card, `None` while widened.
        help (PricingHelp): The tooltips and the definitions of the indicators.
        glossary_button (QToolButton): Opens or closes the glossary.
        glossary (GlossaryPane): The glossary, floating over the right edge of the card (no chart space taken).
        mode_row (QWidget): The mode bar's row (the modes, the hint, the glossary and focus buttons).
        focus_button (QToolButton): Shows the chart alone, or every row back.
        exit_button (QToolButton): Floats over the chart while it is shown alone, bringing the rows back.
        escape (QShortcut): Esc brings the rows back (enabled only while the chart is shown alone).
        compare (ComparePanel): The Compare mode.
        evolution (PriceEvolutionPanel): The Evolution mode's chart.
        evolution_bar (CollapsibleBar): Its pickers, foldable into one line.
        pricing (PricingPanel): The Indicators mode's controls and results.
        indicators (ResultsCard): The Indicators mode: its controls over a tab per indicator view.

    Notes:
        - The mode bar is the card's tab bar (`ResultsCard`): the mode shown is remembered. The hint and the glossary
          button share its row: no row of the card is spent above the modes but the mode bar.
        - In the scrolled Analysis column the card fits the visible height: the chart of the mode shown grows until
          the section is one screen tall (`_fit`), never below `CHART_HEIGHT` (the column then scrolls). Widened, the
          window gives the chart its whole free height.
        - The controls of each mode fold into a one-line summary, the tables under the charts are folded and the
          legends sit beside the charts: the charts take the space, in the card and widened.
        - Every ⓘ, and every table header, explains its indicator, and the glossary opens on it.
        - **Focus** shows the chart alone: the mode bar, the controls, the drawer toggles, the Indicators' sub-tabs
          and, widened, the window's header are hidden (`_on_focus`). A button floating over the chart's bottom-right
          corner, or Esc, brings them back. The chart then takes the whole card, or the whole window.
    """

    INDICATORS_SUFFIX: ClassVar[str] = "/indicators"
    GLOSSARY_MARGIN: ClassVar[int] = 4
    HINT: ClassVar[str] = "Hover a ⓘ or a header: its definition. Double-click a header: the glossary."
    CHART_HEIGHT: ClassVar[int] = 420
    EXIT_TEXT: ClassVar[str] = "⤡ Show the controls"

    def __init__(
        self, key: str, store: ChartStateStore, theme: Theme, loop: StorageLoop, logger: Optional[Logger] = None
    ) -> None:
        """Build the card, its three modes, and its glossary (closed).

        Args:
            key (str): The card key (the mode shown remembered under it).
            store (ChartStateStore): The store of the chart states.
            theme (Theme): The application theme.
            loop (StorageLoop): Runs the database reads off the GUI thread.
            logger (Optional[Logger]): The card logger.
        """
        card_logger = logger if logger else getLogger(__name__)
        help_texts = self._help(card_logger)
        button = QToolButton()
        button.setObjectName("chartTool")
        button.setCheckable(True)
        button.setText(f"ⓘ {help_texts.title('controls', CompareControl.GLOSSARY.value)}")
        button.setToolTip(help_texts.text("controls", CompareControl.GLOSSARY.value))
        focus = QToolButton()
        focus.setObjectName("chartTool")
        focus.setCheckable(True)
        focus.setText(f"⤢ {help_texts.title('controls', CompareControl.FOCUS.value)}")
        focus.setToolTip(help_texts.text("controls", CompareControl.FOCUS.value))
        super().__init__(key, store, QWidget(), card_logger)
        self.controls.hide()
        self.glossary_button, self.focus_button = button, focus
        self.viewport: Optional[QWidget] = None
        self.mode_row: QWidget = self.views.tabs
        self._header(button, focus)
        self.exit_button = QToolButton(self)
        self.exit_button.setObjectName("chartTool")
        self.exit_button.setText(self.EXIT_TEXT)
        self.exit_button.setToolTip("Bring back the mode bar and the controls (Esc)")
        self.exit_button.hide()
        self.escape = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        self.escape.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.escape.setEnabled(False)
        self.help = help_texts
        self.glossary = GlossaryPane(theme, help_texts)
        self.glossary.setParent(self)
        self.compare = ComparePanel(theme, loop, help_texts)
        self.evolution = PriceEvolutionPanel(theme, loop, help_texts=help_texts)
        self.evolution_bar = CollapsibleBar("Evolution", self.evolution.controls)
        self.pricing = PricingPanel(theme, loop)
        self.indicators = ResultsCard(f"{key}{self.INDICATORS_SUFFIX}", store, self.pricing)
        self.indicators.add_views(self.pricing.result_views())
        evolution_body = QWidget()
        evolution_layout = QVBoxLayout(evolution_body)
        evolution_layout.setContentsMargins(0, 0, 0, 0)
        evolution_layout.addWidget(self.evolution_bar)
        evolution_layout.addWidget(self.evolution, 1)
        for mode, body in (
            (PricesMode.COMPARE, self.compare),
            (PricesMode.EVOLUTION, evolution_body),
            (PricesMode.INDICATORS, self.indicators),
        ):
            control = f"mode-{mode.value}"
            self.add_view(
                mode.value, self.help.title("controls", control), body, None, self.help.text("controls", control)
            )
        self.glossary_button.toggled.connect(self._on_glossary)
        self.focus_button.toggled.connect(self._on_focus)
        self.exit_button.clicked.connect(lambda: self.focus_button.setChecked(False))
        self.escape.activated.connect(lambda: self.focus_button.setChecked(False))
        self.views.changed.connect(lambda _: QTimer.singleShot(0, self._fit))
        self.glossary.closed.connect(lambda: self.glossary_button.setChecked(False))
        self.compare.glossary_requested.connect(self.show_indicator)
        self.pricing.overview.view_requested.connect(self._on_finding)
        for table in self.pricing.tables.values():
            header = table.horizontalHeader()
            if header is not None:
                header.sectionDoubleClicked.connect(lambda section, shown=table: self._on_header(shown, section))
        self.logger.debug("Prices card built: compare, evolution and indicators.")

    ############################
    # Internal Helpers Methods #
    ############################

    def _help(self, logger: Logger) -> PricingHelp:
        """Read the tooltips and the definitions.

        Args:
            logger (Logger): The card logger.

        Returns:
            PricingHelp: The help, empty when it cannot be read.
        """
        try:
            return PricingHelpLoader(logger).load()
        except PricingError as e:
            logger.error("The price help cannot be read: the definitions are missing (%s).", e)
            return PricingHelp()

    def _header(self, button: QToolButton, focus: QToolButton) -> None:
        """Put the hint, the glossary and the focus buttons on the mode bar's row (no row of their own).

        Args:
            button (QToolButton): The glossary button.
            focus (QToolButton): The focus button.
        """
        layout = self.views.layout()
        if not isinstance(layout, QBoxLayout):
            self.logger.warning("The mode bar cannot take the glossary button: it stays apart.")
            self.controls.show()
            row = QHBoxLayout(self.controls)
            row.addWidget(button)
            row.addWidget(focus)
            return
        header = QWidget()
        row = QHBoxLayout(header)
        row.setContentsMargins(0, 0, 0, 0)
        layout.removeWidget(self.views.tabs)
        row.addWidget(self.views.tabs)
        hint = QLabel(self.HINT)
        hint.setObjectName("muted")
        hint.setToolTip(self.HINT)
        hint.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        hint.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        row.addWidget(hint, 1)
        row.addWidget(button)
        row.addWidget(focus)
        layout.insertWidget(0, header)
        self.mode_row = header
        self.logger.debug("Glossary button placed on the mode bar.")

    def _shown_chart(self) -> Optional[QWidget]:
        """Get the chart of the mode shown, the one fitted to the visible height.

        Returns:
            Optional[QWidget]: The Compare charts or the Evolution chart, `None` for the Indicators (their own tabs).
        """
        match self.current_key():
            case PricesMode.COMPARE.value:
                return self.compare.charts
            case PricesMode.EVOLUTION.value:
                return self.evolution.chart
            case _:
                return None

    def _section(self, area: QScrollArea) -> QWidget:
        """Get the section of the scrolled column holding the card (its header above the card).

        Args:
            area (QScrollArea): The scrolled column.

        Returns:
            QWidget: The column's child holding the card, the card itself when it is the child.
        """
        widget: QWidget = self
        parent = widget.parentWidget()
        while parent is not None and parent is not area.widget():
            widget, parent = parent, parent.parentWidget()
        return widget

    def _scroll_area(self) -> Optional[QScrollArea]:
        """Find the scrolled column holding the card.

        Returns:
            Optional[QScrollArea]: The column, `None` while the card is widened in its own window.
        """
        parent = self.parentWidget()
        while parent is not None and not isinstance(parent, QScrollArea):
            parent = parent.parentWidget()
        return parent

    def _fit(self) -> None:
        """Grow the chart of the mode shown until the card's section fills the visible height of the column.

        Notes:
            - The chart is grown or shrunk by what the section is taller or shorter than the visible height, and
              refitted at each resize of the card (a mode's controls folded or unfolded): it settles once the
              section is one screen tall, a fit changing nothing resizing nothing.
        """
        chart = self._shown_chart()
        if chart is None or sip.isdeleted(self):
            return
        area = self._scroll_area()
        if area is None or self.viewport is None:
            chart.setMinimumHeight(self.CHART_HEIGHT)
            return
        excess = self._section(area).height() - self.viewport.height()
        height = max(self.CHART_HEIGHT, chart.height() - excess)
        if height != chart.minimumHeight():
            chart.setMinimumHeight(height)
            self.logger.debug(
                "Chart of %s fitted to %d px (visible height %d).", self.current_key(), height, self.viewport.height()
            )

    def _watch_viewport(self) -> None:
        """Follow the visible height of the scrolled column holding the card (none while widened)."""
        area = self._scroll_area()
        viewport = area.viewport() if area is not None else None
        if viewport is self.viewport:
            return
        if self.viewport is not None and not sip.isdeleted(self.viewport):
            self.viewport.removeEventFilter(self)
        self.viewport = viewport
        if viewport is not None:
            viewport.installEventFilter(self)
        self.logger.debug("Prices card %s.", "in the scrolled column" if viewport is not None else "widened")

    def _place_exit(self) -> None:
        """Float the button bringing the rows back over the bottom-right corner (under the legend, not over it)."""
        hint = self.exit_button.sizeHint()
        margin = self.GLOSSARY_MARGIN
        self.exit_button.setGeometry(
            self.width() - hint.width() - margin, self.height() - hint.height() - margin, hint.width(), hint.height()
        )
        self.exit_button.raise_()

    def _focus_window(self) -> None:
        """Hide the header of the window the card is widened in while the chart is shown alone (none in the column)."""
        window = self.window()
        if isinstance(window, ChartWindow):
            window.set_focused(self.focus_button.isChecked())

    def _on_focus(self, focused: bool) -> None:
        """Show the chart alone, or every row back.

        Args:
            focused (bool): Whether only the chart is shown.
        """
        rows = (
            self.mode_row,
            self.compare.bar,
            self.evolution_bar,
            self.indicators.controls,
            self.indicators.views.tabs,
        )
        for row in rows:
            row.setVisible(not focused)
        for drawer in (self.compare.drawer, *self.pricing.views.values()):
            drawer.set_focused(focused)
        if focused and self.glossary_button.isChecked():
            self.glossary_button.setChecked(False)
        self._focus_window()
        self.escape.setEnabled(focused)
        self.exit_button.setVisible(focused)
        if focused:
            self._place_exit()
        self.logger.info("Prices card %s.", "focused on its chart" if focused else "back to its controls")

    def _place_glossary(self) -> None:
        """Float the glossary over the right edge of the card, under the mode bar."""
        tabs = self.views.tabs
        top = tabs.mapTo(self, QPoint(0, tabs.height())).y() + self.GLOSSARY_MARGIN
        width = min(self.glossary.WIDTH, max(self.width() - 2 * self.GLOSSARY_MARGIN, 200))
        self.glossary.setGeometry(
            self.width() - width - self.GLOSSARY_MARGIN,
            top,
            width,
            max(self.height() - top - self.GLOSSARY_MARGIN, 200),
        )
        self.glossary.raise_()

    def _on_glossary(self, opened: bool) -> None:
        """Open or close the glossary.

        Args:
            opened (bool): Whether it is shown.
        """
        if opened:
            self._place_glossary()
            self.glossary.show()
            self.glossary.raise_()
        else:
            self.glossary.hide()
        self.logger.debug("Glossary %s.", "opened" if opened else "closed")

    def _on_finding(self, key: str) -> None:
        """Show the Indicators view of a finding of the overview.

        Args:
            key (str): The view of the finding.
        """
        self.select(PricesMode.INDICATORS.value)
        self.indicators.select(key)

    def _show_indicator(self, key: str) -> None:
        """Open the glossary on an indicator.

        Args:
            key (str): The indicator.
        """
        if self.glossary.show_indicator(key):
            self.glossary_button.blockSignals(True)
            self.glossary_button.setChecked(True)
            self.glossary_button.blockSignals(False)
            self._place_glossary()

    def _on_header(self, table: ReportTable, section: int) -> None:
        """Open the glossary on the indicator of a table header double-clicked.

        Args:
            table (ReportTable): The table.
            section (int): The column.
        """
        item = table.horizontalHeaderItem(section)
        title = item.text() if item is not None else ""
        key = next((entry.key for entry in self.help.columns if entry.title == title), None)
        if key is None:
            self.logger.debug("No indicator under the header %r.", title)
            return
        self._show_indicator(key)

    ############################
    # Publicly Exposed Methods #
    ############################

    def show_indicator(self, key: str) -> None:
        """Open the glossary on an indicator.

        Args:
            key (str): The indicator.
        """
        self._show_indicator(key)

    def set_profiles(self, profiles: Sequence[UsageProfile]) -> None:
        """Offer the usage profiles to every mode.

        Args:
            profiles (Sequence[UsageProfile]): The profiles.
        """
        self.compare.set_profiles(profiles)
        self.evolution.set_profiles(profiles)
        self.pricing.set_profiles(list(profiles))
        self.logger.debug("%d usage profiles offered to the Prices card.", len(profiles))

    def refresh(self) -> None:
        """Forget the results read (a dataset was written)."""
        self.evolution.clear_results()
        self.pricing.refresh()
        self.logger.debug("Prices card refreshed.")

    def resizeEvent(self, event: Optional[QResizeEvent]) -> None:
        """Keep the glossary over the right edge, and the chart fitted to the visible height (Qt override).

        Args:
            event (Optional[QResizeEvent]): The resize event.
        """
        super().resizeEvent(event)
        if self.glossary.isVisible():
            self._place_glossary()
        if self.exit_button.isVisible():
            self._place_exit()
        if self.viewport is not None:
            QTimer.singleShot(0, self._fit)

    def showEvent(self, event: Optional[QShowEvent]) -> None:
        """Fit the chart to the visible height of the column, or of the widened window, focused or not (Qt override).

        Args:
            event (Optional[QShowEvent]): The show event.
        """
        super().showEvent(event)
        self._watch_viewport()
        self._focus_window()
        QTimer.singleShot(0, self._fit)

    def eventFilter(self, watched: Optional[QObject], event: Optional[QEvent]) -> bool:
        """Refit the chart when the visible height of the column changes (Qt override).

        Args:
            watched (Optional[QObject]): The object watched (the column's viewport).
            event (Optional[QEvent]): Its event.

        Returns:
            bool: Whether the event was consumed (never).
        """
        if watched is self.viewport and event is not None and event.type() == QEvent.Type.Resize:
            QTimer.singleShot(0, self._fit)
        return super().eventFilter(watched, event)
