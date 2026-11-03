from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Tuple

# Third Party Imports.
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QDialog, QHBoxLayout, QPushButton, QSpinBox, QWidget

# First Party Imports.
from gui.analysis.drivers.notes.criterion_tooltip import CriterionTooltip
from gui.analysis.drivers.pickers.metric_picker_dialog import MetricPickerDialog
from gui.theme import Theme
from gui.widgets.compact_combo import CompactCombo
from models.drivers.enums import DriverRole, DriverScope, ProviderMetric
from models.drivers.help.driver_help import DriverHelp
from models.drivers.metrics.metric_catalog import MetricCatalog
from models.drivers.query.driver_query import DriverQuery

type DriverSelection = Tuple[List[ProviderMetric], List[ProviderMetric], List[ProviderMetric], DriverScope, int]


class DriverControls(QWidget):
    """The pickers of the "Rise drivers" analysis: targets, criteria, controls, scope and lag.

    Attributes:
        DEFAULT_CRITERIA (ClassVar[Tuple[ProviderMetric, ...]]): The criteria picked at first (those the crawled
            data measure for most providers).
        MAX_CRITERIA (ClassVar[int]): The most criteria an analysis takes.
        MAX_CONTROLS (ClassVar[int]): The most controls an analysis takes.
        SHOWN_NAMES (ClassVar[int]): The names a picker button shows before counting the others.
        TITLES (ClassVar[Dict[DriverRole, str]]): The title of each picker button.
        run_requested (pyqtSignal): Emitted when the analysis is asked for.
        export_requested (pyqtSignal): Emitted when the observations are asked for as CSV.
        changed (pyqtSignal): Emitted when a picker changes (the role legend follows).
        catalog (MetricCatalog): The definitions of the criteria and the targets.
        tooltips (CriterionTooltip): Writes the tooltip of every criterion, choice and button, and the definition
            cards of the dialogs.
        targets (List[ProviderMetric]): The targets picked, each analysed by a run of its own.
        criteria (List[ProviderMetric]): The criteria picked.
        controls (List[ProviderMetric]): The controls picked.
        targets_button (QPushButton): Opens the dialog of the targets.
        criteria_button (QPushButton): Opens the dialog of the criteria.
        controls_button (QPushButton): Opens the dialog of the controls held constant in the partial correlations.
        scope_box (CompactCombo): The latest quarter of each provider, or every quarter (panel).
        lag_box (QSpinBox): How many quarters the criteria lead the target (panel only).
        run_button (QPushButton): Runs the analysis of every target.
        export_button (QPushButton): Exports the observations as CSV.
        logger (Logger): The controls logger.

    Notes:
        The targets, criteria and controls are picked in a dialog each (`MetricPickerDialog`), several at once, with
        the definition of each metric and how to read it. A target also picked as a criterion or a control is left
        out of its own run only.
    """

    DEFAULT_CRITERIA: ClassVar[Tuple[ProviderMetric, ...]] = (
        ProviderMetric.PRODUCTS,
        ProviderMetric.CATEGORIES,
        ProviderMetric.AI_SHARE,
        ProviderMetric.DEVELOPER_SHARE,
        ProviderMetric.MARKETPLACE_SIZE,
        ProviderMetric.MENTIONS,
    )
    MAX_CRITERIA: ClassVar[int] = 16
    MAX_CONTROLS: ClassVar[int] = 4
    SHOWN_NAMES: ClassVar[int] = 2
    TITLES: ClassVar[Dict[DriverRole, str]] = {
        DriverRole.TARGET: "Targets",
        DriverRole.CRITERION: "Criteria",
        DriverRole.CONTROL: "Controls",
    }

    run_requested = pyqtSignal()
    export_requested = pyqtSignal()
    changed = pyqtSignal()

    def __init__(
        self, catalog: MetricCatalog, logger: Optional[Logger] = None, tooltips: Optional[CriterionTooltip] = None
    ) -> None:
        """Build the pickers, the first target and the default criteria picked.

        Args:
            catalog (MetricCatalog): The definitions of the criteria and the targets.
            logger (Optional[Logger]): The controls logger.
            tooltips (Optional[CriterionTooltip]): The tooltip writer, one without explanations by default.
        """
        super().__init__()
        self.catalog = catalog
        self.logger = logger if logger else getLogger(__name__)
        self.tooltips = tooltips if tooltips else CriterionTooltip(Theme(), catalog, DriverHelp(), self.logger)
        targets = catalog.targets()
        self.targets: List[ProviderMetric] = [targets[0].metric] if targets else []
        self.criteria: List[ProviderMetric] = [metric for metric in self.DEFAULT_CRITERIA if catalog.get(metric)]
        self.controls: List[ProviderMetric] = []
        self.targets_button = QPushButton()
        self.criteria_button = QPushButton()
        self.controls_button = QPushButton()
        self.scope_box = CompactCombo(18)
        self.scope_box.addItem("Latest quarter", DriverScope.CROSS_SECTION.value)
        self.scope_box.addItem("Every quarter (panel)", DriverScope.PANEL.value)
        self.lag_box = QSpinBox()
        self.lag_box.setRange(0, 8)
        self.lag_box.setValue(1)
        self.lag_box.setSuffix(" q lag")
        self.run_button = QPushButton("Run")
        self.export_button = QPushButton("Export CSV")
        self.export_button.setToolTip("Save the observations of the target shown")
        self.export_button.setEnabled(False)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        for widget in (self.targets_button, self.criteria_button, self.controls_button, self.scope_box, self.lag_box):
            layout.addWidget(widget)
        layout.addStretch(1)
        layout.addWidget(self.run_button)
        layout.addWidget(self.export_button)
        self.refresh_tooltips()
        self._on_scope()
        self._label()
        self.targets_button.clicked.connect(self._on_targets)
        self.criteria_button.clicked.connect(self._on_criteria)
        self.controls_button.clicked.connect(self._on_controls)
        self.scope_box.currentIndexChanged.connect(self._on_scope)
        self.lag_box.valueChanged.connect(self._describe)
        self.lag_box.valueChanged.connect(self.changed)
        self.run_button.clicked.connect(self.run_requested)
        self.export_button.clicked.connect(self.export_requested)
        self.logger.debug("Driver controls built with %d targets offered.", len(targets))

    ############################
    # Internal Helpers Methods #
    ############################

    def _picks(self, role: DriverRole) -> List[ProviderMetric]:
        """Get the metrics picked for a role.

        Args:
            role (DriverRole): Target, criterion or control.

        Returns:
            List[ProviderMetric]: The picks, empty for another role.
        """
        match role:
            case DriverRole.TARGET:
                self.logger.info("%d targets picked.", len(self.targets))
                return self.targets
            case DriverRole.CRITERION:
                self.logger.info("%d criteria picked.", len(self.criteria))
                return self.criteria
            case DriverRole.CONTROL:
                self.logger.info("%d controls picked.", len(self.controls))
                return self.controls
            case _:
                self.logger.info("The %s role takes no metric picks.", role.value)
                return []

    def _limit(self, role: DriverRole) -> Optional[int]:
        """Get the most metrics a role takes.

        Args:
            role (DriverRole): Target, criterion or control.

        Returns:
            Optional[int]: The limit, `None` for the targets (one run each).
        """
        match role:
            case DriverRole.CRITERION:
                self.logger.info("The criteria are limited to %d.", self.MAX_CRITERIA)
                return self.MAX_CRITERIA
            case DriverRole.CONTROL:
                self.logger.info("The controls are limited to %d.", self.MAX_CONTROLS)
                return self.MAX_CONTROLS
            case _:
                self.logger.info("The %s role has no limit.", role.value)
                return None

    def _scope(self) -> DriverScope:
        """Get the scope picked.

        Returns:
            DriverScope: The latest quarter or every quarter.
        """
        return DriverScope(str(self.scope_box.currentData() or DriverScope.CROSS_SECTION.value))

    def _summary(self, role: DriverRole) -> str:
        """Write the text of a picker button: its first picks and how many others.

        Args:
            role (DriverRole): Target, criterion or control.

        Returns:
            str: e.g. `Targets: EBITDA, Revenue +2 ▾`.
        """
        picks = self._picks(role)
        self.logger.debug("Button of the %s role shows %d picks.", role.value, len(picks))
        names = [self.catalog.label(metric) for metric in picks[: self.SHOWN_NAMES]]
        others = len(picks) - len(names)
        shown = ", ".join(names) + (f" +{others}" if others else "") if names else "none"
        return f"{self.TITLES[role]}: {shown} ▾"

    def _describe(self) -> None:
        """Write the tooltips following the selection: the picks of each button, and what Run computes."""
        scope, lag = self._scope(), self.lag_box.value()
        for role, button in (
            (DriverRole.TARGET, self.targets_button),
            (DriverRole.CRITERION, self.criteria_button),
            (DriverRole.CONTROL, self.controls_button),
        ):
            button.setToolTip(self.tooltips.picked(role, self._picks(role)))
        target = self.targets[0] if self.targets else None
        criteria = [metric for metric in self.criteria if metric is not target]
        controls = [metric for metric in self.controls if metric is not target]
        resamples = int(DriverQuery.model_fields["bootstrap"].default)
        self.run_button.setToolTip(
            self.tooltips.run(
                target,
                criteria,
                controls,
                scope,
                lag if scope is DriverScope.PANEL else 0,
                resamples,
                max(len(self.targets) - 1, 0),
            )
        )
        self.logger.debug(
            "Driver selection described: %d targets, %d criteria, %d controls, %s scope, lag %d.",
            len(self.targets),
            len(self.criteria),
            len(self.controls),
            scope.value,
            lag,
        )

    def _label(self) -> None:
        """Write the picks on their buttons, and allow a run with a target and a criterion."""
        self.targets_button.setText(self._summary(DriverRole.TARGET))
        self.criteria_button.setText(self._summary(DriverRole.CRITERION))
        self.controls_button.setText(self._summary(DriverRole.CONTROL))
        runnable = any(metric is not target for target in self.targets for metric in self.criteria)
        self.run_button.setEnabled(runnable)
        self.logger.debug(
            "%d targets, %d criteria and %d controls picked, the analysis %s run.",
            len(self.targets),
            len(self.criteria),
            len(self.controls),
            "can" if runnable else "cannot",
        )
        self._describe()
        self.changed.emit()

    def _picker(self, role: DriverRole) -> MetricPickerDialog:
        """Build the dialog of a role, its current picks checked.

        Args:
            role (DriverRole): Target, criterion or control.

        Returns:
            MetricPickerDialog: The dialog, not shown yet.
        """
        self.logger.debug("Building the dialog of the %s role.", role.value)
        defaults: Tuple[ProviderMetric, ...] = ()
        match role:
            case DriverRole.TARGET:
                self.logger.info("The targets dialog defaults to the first target of the catalogue.")
                targets = self.catalog.targets()
                defaults = (targets[0].metric,) if targets else ()
            case DriverRole.CRITERION:
                self.logger.info("The criteria dialog defaults to %d criteria.", len(self.DEFAULT_CRITERIA))
                defaults = self.DEFAULT_CRITERIA
        return MetricPickerDialog(
            self.tooltips.theme,
            self.catalog,
            self.tooltips,
            role,
            self._picks(role),
            self._limit(role),
            defaults,
            self.logger,
            self,
        )

    def _apply(self, role: DriverRole, picks: List[ProviderMetric]) -> None:
        """Keep the picks of a role (accepted in its dialog), within its limit.

        Args:
            role (DriverRole): Target, criterion or control.
            picks (List[ProviderMetric]): The metrics picked.
        """
        limit = self._limit(role)
        kept = list(dict.fromkeys(metric for metric in picks if self.catalog.get(metric) is not None))
        if limit is not None and len(kept) > limit:
            self.logger.warning("%d %s picks, %d kept (the limit).", len(kept), role.value, limit)
            kept = kept[:limit]
        match role:
            case DriverRole.TARGET:
                self.logger.info("Keeping %d targets.", len(kept))
                self.targets = kept
            case DriverRole.CRITERION:
                self.logger.info("Keeping %d criteria.", len(kept))
                self.criteria = kept
            case DriverRole.CONTROL:
                self.logger.info("Keeping %d controls.", len(kept))
                self.controls = kept
            case _:
                self.logger.info("The %s role keeps no metric.", role.value)
                self.logger.warning("The %s role has no picks: nothing kept.", role.value)
                return
        self.logger.info("%d %s picked.", len(kept), role.value)
        self._label()

    def _open(self, role: DriverRole) -> None:
        """Open the picker of a role: the dialog of the targets, criteria or controls, the scope or the lag.

        Args:
            role (DriverRole): The role.
        """
        self.logger.debug("Opening the %s picker.", role.value)
        match role:
            case DriverRole.TARGET | DriverRole.CRITERION | DriverRole.CONTROL:
                self.logger.info("Opening the dialog of the %s role.", role.value)
                dialog = self._picker(role)
                if dialog.exec() == QDialog.DialogCode.Accepted:
                    self._apply(role, dialog.picks())
                else:
                    self.logger.debug("The %s picker was cancelled.", role.value)
            case DriverRole.SCOPE:
                self.logger.info("Opening the scope list.")
                self.scope_box.setFocus()
                self.scope_box.showPopup()
            case DriverRole.LAG:
                self.logger.info("Focusing the lag (panel scope).")
                if not self.lag_box.isEnabled():
                    self.scope_box.setCurrentIndex(self.scope_box.findData(DriverScope.PANEL.value))
                self.lag_box.setFocus()
                self.lag_box.selectAll()

    def _on_targets(self) -> None:
        """Open the dialog of the targets."""
        self._open(DriverRole.TARGET)

    def _on_criteria(self) -> None:
        """Open the dialog of the criteria."""
        self._open(DriverRole.CRITERION)

    def _on_controls(self) -> None:
        """Open the dialog of the controls."""
        self._open(DriverRole.CONTROL)

    def _on_scope(self) -> None:
        """Allow the lag in a panel only."""
        panel = self._scope() is DriverScope.PANEL
        self.logger.debug("Driver scope picked: %s, the lag is %s.", self._scope().value, "on" if panel else "off")
        self.lag_box.setEnabled(panel)
        self._describe()
        self.changed.emit()

    ############################
    # Publicly Exposed Methods #
    ############################

    def refresh_tooltips(self) -> None:
        """Write the tooltip of every button and scope again (the coverage was read)."""
        for index in range(self.scope_box.count()):
            scope = DriverScope(str(self.scope_box.itemData(index)))
            self.scope_box.setItemData(index, self.tooltips.scope(scope), Qt.ItemDataRole.ToolTipRole)
        self.scope_box.setToolTip(self.tooltips.role(DriverRole.SCOPE))
        self.lag_box.setToolTip(self.tooltips.role(DriverRole.LAG))
        self._describe()
        self.logger.debug("Driver tooltips written.")

    def picker(self, role: DriverRole) -> MetricPickerDialog:
        """Build the dialog of a role, its current picks checked.

        Args:
            role (DriverRole): Target, criterion or control.

        Returns:
            MetricPickerDialog: The dialog, not shown yet.
        """
        return self._picker(role)

    def apply(self, role: DriverRole, picks: List[ProviderMetric]) -> None:
        """Keep the picks of a role (accepted in its dialog), within its limit.

        Args:
            role (DriverRole): Target, criterion or control.
            picks (List[ProviderMetric]): The metrics picked.
        """
        self._apply(role, picks)

    def set_targets(self, targets: List[ProviderMetric]) -> None:
        """Pick targets, replacing the others.

        Args:
            targets (List[ProviderMetric]): The targets.
        """
        self.apply(DriverRole.TARGET, targets)

    def set_checked(self, criteria: List[ProviderMetric], controls: Optional[List[ProviderMetric]] = None) -> None:
        """Pick criteria and controls, replacing the others.

        Args:
            criteria (List[ProviderMetric]): The criteria.
            controls (Optional[List[ProviderMetric]]): The controls, none by default.
        """
        self.logger.debug("Picking %d criteria and %d controls.", len(criteria), len(controls or []))
        self.criteria = list(dict.fromkeys(criteria))[: self.MAX_CRITERIA]
        self.controls = list(dict.fromkeys(controls or []))[: self.MAX_CONTROLS]
        self._label()

    def selection(self) -> DriverSelection:
        """Get what is picked, even when no analysis can run yet.

        Returns:
            DriverSelection: The targets, the criteria, the controls, the scope and the lag.
        """
        return list(self.targets), list(self.criteria), list(self.controls), self._scope(), self.lag_box.value()

    def open_picker(self, role: DriverRole) -> None:
        """Open the picker of a role (a button or a chip of the role legend was clicked).

        Args:
            role (DriverRole): The role.
        """
        self._open(role)

    def queries(self) -> List[DriverQuery]:
        """Build the analyses picked: one per target, with the same criteria and controls.

        Returns:
            List[DriverQuery]: The analyses, in the order of the targets, empty without a target or a criterion (a
                target whose only criterion is itself has no analysis).
        """
        scope = self._scope()
        lag = self.lag_box.value() if scope is DriverScope.PANEL else 0
        queries = []
        for target in self.targets:
            criteria = [metric for metric in self.criteria if metric is not target][: self.MAX_CRITERIA]
            if not criteria:
                self.logger.warning("No analysis of %s: its only criterion is itself.", target.value)
                continue
            controls = [metric for metric in self.controls if metric is not target][: self.MAX_CONTROLS]
            queries.append(DriverQuery(target=target, criteria=criteria, controls=controls, scope=scope, lag=lag))
        if not queries:
            self.logger.warning("No analysis to run: %d targets, %d criteria.", len(self.targets), len(self.criteria))
        else:
            self.logger.debug("%d driver queries built (%s scope, lag %d).", len(queries), scope.value, lag)
        return queries
