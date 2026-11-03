from __future__ import annotations

# Standard Library Imports.
from functools import partial
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Sequence

# Third Party Imports.
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

# First Party Imports.
from gui.analysis.drivers.notes.criterion_tooltip import CriterionTooltip
from gui.analysis.drivers.pickers.definition_view import DefinitionView
from gui.analysis.drivers.pickers.metric_tree import MetricTree
from gui.layout.flow_layout import FlowLayout
from gui.theme import Theme
from models.drivers.enums import DriverRole, ProviderMetric
from models.drivers.metrics.metric_catalog import MetricCatalog


class MetricPickerDialog(QDialog):
    """Pick the targets, the criteria or the controls of the "Rise drivers" analysis, several at once.

    Attributes:
        WIDTH (ClassVar[int]): The width the dialog opens at, in pixels.
        HEIGHT (ClassVar[int]): The height the dialog opens at, in pixels.
        CHIPS_HEIGHT (ClassVar[int]): The tallest the area of the picked chips gets before it scrolls.
        TITLES (ClassVar[Dict[DriverRole, str]]): The window title of each role.
        NOTES (ClassVar[Dict[DriverRole, str]]): What a pick of each role does to the runs.
        STYLE (ClassVar[str]): The style sheet of the dialog, filled with the theme colours.
        theme (Theme): The application theme.
        catalog (MetricCatalog): The definitions of the metrics.
        tooltips (CriterionTooltip): Writes the tooltips and the definition cards.
        role (DriverRole): Target, criterion or control.
        limit (Optional[int]): The most metrics picked, `None` without limit.
        defaults (List[ProviderMetric]): The metrics "Defaults" picks.
        order (List[ProviderMetric]): The metrics picked, in the order they were picked (the newest are dropped
            first when the limit is passed).
        search (QLineEdit): Filters the metrics by their words.
        with_data (QCheckBox): Shows only the metrics with stored measures.
        tree (MetricTree): The metrics, by family.
        card (DefinitionView): The definition card of the metric focused.
        counter (QLabel): How many metrics are picked.
        message (QLabel): Why a pick was refused, or what is missing.
        chips (QWidget): One removable chip per metric picked.
        chips_area (QScrollArea): Holds the chips, as tall as they need up to `CHIPS_HEIGHT`.
        buttons (QDialogButtonBox): OK and Cancel.
        logger (Logger): The dialog logger.

    Notes:
        Every text comes from the definitions (`conf/metrics/metrics.yaml`) and the `drivers` help: the role, the
        family titles, the periods and the reading of each metric. A target or a criterion must be picked to
        accept, a control need not.
    """

    WIDTH: ClassVar[int] = 1120
    HEIGHT: ClassVar[int] = 700
    CHIPS_HEIGHT: ClassVar[int] = 64
    TITLES: ClassVar[Dict[DriverRole, str]] = {
        DriverRole.TARGET: "Pick the targets",
        DriverRole.CRITERION: "Pick the criteria",
        DriverRole.CONTROL: "Pick the controls",
    }
    NOTES: ClassVar[Dict[DriverRole, str]] = {
        DriverRole.TARGET: "Each target is analysed by a run of its own, with the same criteria and controls. "
        "A target also picked as a criterion is left out of its own run only.",
        DriverRole.CRITERION: "About one criterion per 10 providers keeps the regression stable. A criterion which is "
        "also a target is left out of that target's run only.",
        DriverRole.CONTROL: "A control is held constant in the partial correlations: what a criterion adds beyond it. "
        "Controls are not ranked themselves.",
    }
    STYLE: ClassVar[str] = """
        QDialog#metricPicker {{ background-color: {window}; }}
        QFrame#pickerHeader {{ background-color: {surface}; border: 1px solid {border}; border-left: 4px solid {role};
            border-radius: 8px; }}
        QFrame#pickerHeader QLabel {{ background: transparent; }}
        QLabel#pickerRole {{ color: {role}; font-size: 11px; font-weight: 700; letter-spacing: 1px; }}
        QLabel#pickerTitle {{ font-size: 18px; font-weight: 700; }}
        QLabel#pickerSummary {{ color: {muted}; }}
        QLabel#pickerCounter {{ color: {accent}; font-size: 13px; font-weight: 700; }}
        QLabel#pickerMessage {{ color: {warning}; background: transparent; }}
        QTreeWidget#metricTree {{ background-color: {surface}; border: 1px solid {border}; border-radius: 8px;
            padding: 4px; }}
        QTreeWidget#metricTree::item {{ padding: 3px 2px; }}
        QTreeWidget#metricTree::item:selected, QTreeWidget#metricTree::item:hover {{
            background-color: {surface_alt}; color: {text}; }}
        QTextBrowser#definitionCard {{ background-color: {surface}; border: 1px solid {border}; border-radius: 8px;
            padding: 16px; }}
        QScrollArea#pickerChips {{ background: transparent; border: none; }}
        QWidget#pickerChipsBody {{ background: transparent; }}
        QToolButton#pickChip {{ background-color: {surface_alt}; border: 1px solid {border}; border-radius: 11px;
            padding: 2px 10px; }}
        QToolButton#pickChip:hover {{ border-color: {danger}; color: {danger}; }}
    """

    def __init__(
        self,
        theme: Theme,
        catalog: MetricCatalog,
        tooltips: CriterionTooltip,
        role: DriverRole,
        picked: Sequence[ProviderMetric],
        limit: Optional[int] = None,
        defaults: Sequence[ProviderMetric] = (),
        logger: Optional[Logger] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        """Build the dialog with the current picks checked.

        Args:
            theme (Theme): The application theme.
            catalog (MetricCatalog): The definitions of the metrics.
            tooltips (CriterionTooltip): The tooltip and card writer.
            role (DriverRole): Target, criterion or control.
            picked (Sequence[ProviderMetric]): The metrics picked so far.
            limit (Optional[int]): The most metrics picked, `None` without limit.
            defaults (Sequence[ProviderMetric]): The metrics "Defaults" picks.
            logger (Optional[Logger]): The dialog logger.
            parent (Optional[QWidget]): The parent widget.
        """
        super().__init__(parent)
        self.theme, self.catalog, self.tooltips, self.role, self.limit = theme, catalog, tooltips, role, limit
        self.logger = logger if logger else getLogger(__name__)
        self.defaults = list(defaults)
        self.setObjectName("metricPicker")
        self.setWindowTitle(self.TITLES.get(role, "Pick the metrics"))
        self.resize(self.WIDTH, self.HEIGHT)
        self.setStyleSheet(
            self.STYLE.format(
                window=theme.WINDOW,
                surface=theme.SURFACE,
                surface_alt=theme.SURFACE_ALT,
                border=theme.BORDER,
                text=theme.TEXT,
                muted=theme.TEXT_MUTED,
                accent=theme.ACCENT,
                warning=theme.WARNING,
                danger=theme.DRIVER_NEGATIVE,
                role=theme.driver_role_color(role).name(),
            )
        )
        offered = catalog.targets() if role is DriverRole.TARGET else catalog.definitions
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search a metric, a family or a word of its definition")
        self.search.setClearButtonEnabled(True)
        self.with_data = QCheckBox("Only metrics with stored measures")
        self.tree = MetricTree(theme, catalog, tooltips, role, offered, self.logger)
        self.card = DefinitionView(theme, tooltips, role, self.logger)
        self.counter = QLabel()
        self.counter.setObjectName("pickerCounter")
        self.message = QLabel()
        self.message.setObjectName("pickerMessage")
        self.message.setWordWrap(True)
        self.chips = QWidget()
        self.chips.setObjectName("pickerChipsBody")
        FlowLayout(self.chips, gap=6, logger=self.logger)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        defaults_button = QPushButton("Defaults")
        defaults_button.setToolTip("Pick the metrics picked at first")
        clear_button = QPushButton("Clear")
        clear_button.setToolTip("Pick none")
        self.buttons.addButton(defaults_button, QDialogButtonBox.ButtonRole.ResetRole)
        self.buttons.addButton(clear_button, QDialogButtonBox.ButtonRole.ActionRole)
        self.order: List[ProviderMetric] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)
        layout.addWidget(self._header())
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(6)
        left_layout.addWidget(self.search)
        left_layout.addWidget(self.with_data)
        left_layout.addWidget(self.tree, 1)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(left)
        splitter.addWidget(self.card)
        splitter.setStretchFactor(0, 9)
        splitter.setStretchFactor(1, 11)
        splitter.setSizes([self.WIDTH * 9 // 20, self.WIDTH * 11 // 20])
        layout.addWidget(splitter, 1)
        self.chips_area = QScrollArea()
        self.chips_area.setObjectName("pickerChips")
        self.chips_area.setWidgetResizable(True)
        self.chips_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.chips_area.setWidget(self.chips)
        layout.addWidget(self.chips_area)
        layout.addWidget(self.message)
        layout.addWidget(self.buttons)
        self.tree.set_picked(list(picked))
        self.order = [metric for metric in picked if metric in self.tree.items]
        self._refresh()
        self.tree.picks_changed.connect(self._on_picks)
        self.tree.focused.connect(self._on_focused)
        self.search.textChanged.connect(self._on_filter)
        self.with_data.toggled.connect(self._on_filter)
        defaults_button.clicked.connect(self._on_defaults)
        clear_button.clicked.connect(self._on_clear)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.search.setFocus()
        self.logger.debug("%s picker opened with %d metrics picked.", role.value, len(self.order))

    ############################
    # Internal Helpers Methods #
    ############################

    def _header(self) -> QFrame:
        """Build the header: the role, the title, what the role does and the count of the picks.

        Returns:
            QFrame: The header.
        """
        explained = self.tooltips.help.role(self.role)
        if explained is None:
            self.logger.warning("The %s role is not explained: the header shows its key.", self.role.value)
        self.logger.debug("Header of the %s picker built.", self.role.value)
        header = QFrame()
        header.setObjectName("pickerHeader")
        layout = QHBoxLayout(header)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(16)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        symbol = f"{explained.symbol}  " if explained is not None else ""
        role_label = QLabel(f"{symbol}{(explained.title if explained else self.role.value).upper()}")
        role_label.setObjectName("pickerRole")
        title = QLabel(explained.summary if explained is not None else self.TITLES.get(self.role, ""))
        title.setObjectName("pickerTitle")
        title.setWordWrap(True)
        summary = QLabel(self.NOTES.get(self.role, ""))
        summary.setObjectName("pickerSummary")
        summary.setWordWrap(True)
        texts.addWidget(role_label)
        texts.addWidget(title)
        texts.addWidget(summary)
        layout.addLayout(texts, 1)
        layout.addWidget(self.counter, 0, Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight)
        return header

    def _say(self, text: str) -> None:
        """Show a message under the picks, or hide the line without one.

        Args:
            text (str): The message, empty to hide it.
        """
        self.message.setText(text)
        self.message.setVisible(bool(text))

    def _chip(self, metric: ProviderMetric) -> QToolButton:
        """Build the chip of a metric picked: clicking it removes the pick.

        Args:
            metric (ProviderMetric): The metric.

        Returns:
            QToolButton: The chip.
        """
        self.logger.debug("Chip of %s built.", metric.value)
        chip = QToolButton()
        chip.setObjectName("pickChip")
        chip.setText(f"{self.catalog.label(metric)}  ✕")
        chip.setToolTip(f"Remove {self.catalog.label(metric)}")
        chip.setCursor(Qt.CursorShape.PointingHandCursor)
        chip.clicked.connect(partial(self._on_chip, metric))
        return chip

    def _refresh(self) -> None:
        """Show the count of the picks, their chips, and allow OK when the picks can run."""
        layout = self.chips.layout()
        if layout is not None:
            while layout.count():
                item = layout.takeAt(0)
                widget = item.widget() if item is not None else None
                if widget is not None:
                    widget.deleteLater()
            for metric in self.tree.picked():
                layout.addWidget(self._chip(metric))
            width = max(self.chips_area.viewport().width(), self.WIDTH - 40)  # type: ignore[union-attr]
            needed = layout.heightForWidth(width) if layout.count() else 0
            self.chips_area.setFixedHeight(min(max(needed, 0) + 4, self.CHIPS_HEIGHT))
            self.chips_area.setVisible(bool(layout.count()))
        count = len(self.order)
        self.counter.setText(f"{count} of {self.limit} picked" if self.limit is not None else f"{count} picked")
        required = self.role in (DriverRole.TARGET, DriverRole.CRITERION)
        ok = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        if ok is not None:
            ok.setEnabled(bool(count) or not required)
        if required and not count:
            self.logger.warning("No %s picked: the dialog cannot be accepted yet.", self.role.value)
            self._say(f"Pick at least one {'target' if self.role is DriverRole.TARGET else 'criterion'}.")
        self.logger.debug("%s picker shows %d picks.", self.role.value, count)

    def _on_picks(self) -> None:
        """Follow the checkboxes: keep the order of the picks, and refuse those past the limit."""
        picked = self.tree.picked()
        kept = [metric for metric in self.order if metric in picked]
        kept += [metric for metric in picked if metric not in kept]
        if kept == self.order:
            return
        self._say("")
        if self.limit is not None and len(kept) > self.limit:
            refused = kept[self.limit :]
            kept = kept[: self.limit]
            self.logger.warning(
                "%d %s picks refused: at most %d can be picked.", len(refused), self.role.value, self.limit
            )
            self.order = kept
            self.tree.set_picked(kept)
            self._refresh()
            self._say(
                f"At most {self.limit} can be picked: {', '.join(self.catalog.label(metric) for metric in refused)} "
                "left out. Clear one to pick another."
            )
            return
        self.order = kept
        self._refresh()

    def _on_chip(self, metric: ProviderMetric, _checked: bool = False) -> None:
        """Remove the pick of a chip clicked.

        Args:
            metric (ProviderMetric): The metric of the chip.
            _checked (bool): The state of the chip button (unused).
        """
        self.logger.debug("%s removed from the %s picks by its chip.", metric.value, self.role.value)
        self.tree.uncheck(metric)

    def _on_focused(self, value: str) -> None:
        """Show the definition of the metric focused or hovered.

        Args:
            value (str): The metric value.
        """
        self.card.show_metric(ProviderMetric(value))

    def _on_filter(self) -> None:
        """Show the metrics matching the search (and with stored measures, when asked)."""
        shown = self.tree.filter(self.search.text(), self.with_data.isChecked())
        self.logger.debug("%s picker filtered: %d metrics shown.", self.role.value, shown)
        if not shown:
            self.logger.warning("No metric of the %s picker matches %r.", self.role.value, self.search.text())
            self._say("No metric matches the search.")
        elif self.message.text() == "No metric matches the search.":
            self._say("")

    def _on_defaults(self) -> None:
        """Pick the metrics picked at first."""
        self.logger.debug("Default %s picks restored.", self.role.value)
        self.tree.set_picked([metric for metric in self.defaults if metric in self.tree.items])

    def _on_clear(self) -> None:
        """Pick none."""
        self.logger.debug("%s picks cleared.", self.role.value)
        self.tree.set_picked([])

    ############################
    # Publicly Exposed Methods #
    ############################

    def picks(self) -> List[ProviderMetric]:
        """Get the metrics picked.

        Returns:
            List[ProviderMetric]: The picks, in the order of the tree (the catalogue order).
        """
        return self.tree.picked()
