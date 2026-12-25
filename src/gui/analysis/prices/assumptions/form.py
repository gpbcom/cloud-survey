from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Tuple

# Third Party Imports.
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QCheckBox, QDoubleSpinBox, QGridLayout, QLabel, QWidget

# First Party Imports.
from models.cloud.prices.profiles.usage_assumptions import UsageAssumptions

type AssumptionField = Tuple[str, str, str, float, float, int]


class AssumptionsForm(QWidget):
    """One level of the usage assumptions: each assumption set here, or kept from the level below.

    Attributes:
        FIELDS (ClassVar[List[AssumptionField]]): The name, label, unit, least and most value, and decimals of each
            assumption.
        FLAGS (ClassVar[List[Tuple[str, str]]]): The name and label of each workload flag (interruptible,
            scheduled, own licences): a yes-or-no assumption, layered like the others.
        changed (pyqtSignal): Emitted when an assumption changes.
        boxes (Dict[str, QDoubleSpinBox]): The value of each assumption.
        flags (Dict[str, QCheckBox]): The value of each workload flag (ticked: yes).
        sets (Dict[str, QCheckBox]): Whether each assumption is set at this level.
        inherited (Dict[str, QLabel]): The value each assumption keeps from the level below.
        logger (Logger): The form logger.

    Notes:
        An assumption not set at this level keeps the value of the level below (`over`), shown greyed beside it: the
        global defaults set every assumption.
    """

    FIELDS: ClassVar[List[AssumptionField]] = [
        ("hours_per_day", "Hours a day an instance runs", "h", 0, 24, 2),
        ("active_days", "Days a month it runs", "days", 0, 31, 4),
        ("uptime", "Share of those hours it runs", "0 to 1", 0, 1, 3),
        ("scale", "Scale of instances and fixed quantities", "×", 0, 10_000, 2),
        ("users", "Active users", "users", 0, 1e10, 0),
        ("requests_per_user_day", "Requests a user makes a day", "requests", 0, 1e7, 2),
        ("egress_gib_per_user", "Egress a user receives a month", "GiB", 0, 1e5, 3),
        ("storage_growth", "Monthly growth of the data stored", "share", 0, 10, 3),
        ("run_minutes", "Length of a job's run", "min", 0.001, 1e5, 3),
        ("office_hours_per_day", "Office hours a day (scheduled items)", "h", 0, 24, 2),
        ("office_days", "Office days a month (scheduled items)", "days", 0, 31, 2),
    ]
    FLAGS: ClassVar[List[Tuple[str, str]]] = [
        ("interruptible", "Interruptible: spot capacity may serve it"),
        ("scheduled", "Scheduled: stopped outside office hours"),
        ("own_licences", "Own licences: Windows and SQL licences brought"),
    ]

    changed = pyqtSignal()

    def __init__(self, inheritable: bool = True, logger: Optional[Logger] = None) -> None:
        """Build the form, every assumption kept from the level below.

        Args:
            inheritable (bool): Whether an assumption may be kept from a level below (not for the global defaults).
            logger (Optional[Logger]): The form logger.
        """
        super().__init__()
        self.logger = logger if logger else getLogger(__name__)
        self.boxes: Dict[str, QDoubleSpinBox] = {}
        self.flags: Dict[str, QCheckBox] = {}
        self.sets: Dict[str, QCheckBox] = {}
        self.inherited: Dict[str, QLabel] = {}
        layout = QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setHorizontalSpacing(8)
        for row, (name, label, unit, low, high, decimals) in enumerate(self.FIELDS):
            check = QCheckBox(label)
            check.setChecked(not inheritable)
            check.setEnabled(inheritable)
            check.setToolTip("Set here: ticked. Kept from the level below: unticked (its value shown greyed).")
            box = QDoubleSpinBox()
            box.setRange(low, high)
            box.setDecimals(decimals)
            box.setSuffix(f" {unit}")
            box.setEnabled(not inheritable)
            kept = QLabel()
            kept.setObjectName("muted")
            check.toggled.connect(box.setEnabled)
            check.toggled.connect(self.changed)
            box.valueChanged.connect(self.changed)
            layout.addWidget(check, row, 0)
            layout.addWidget(box, row, 1)
            layout.addWidget(kept, row, 2)
            self.boxes[name], self.sets[name], self.inherited[name] = box, check, kept
        for row, (name, label) in enumerate(self.FLAGS, len(self.FIELDS)):
            check = QCheckBox(label)
            check.setChecked(not inheritable)
            check.setEnabled(inheritable)
            check.setToolTip("Set here: ticked. Kept from the level below: unticked (its value shown greyed).")
            flag = QCheckBox("yes")
            flag.setEnabled(not inheritable)
            kept = QLabel()
            kept.setObjectName("muted")
            check.toggled.connect(flag.setEnabled)
            check.toggled.connect(self.changed)
            flag.toggled.connect(self.changed)
            layout.addWidget(check, row, 0)
            layout.addWidget(flag, row, 1)
            layout.addWidget(kept, row, 2)
            self.flags[name], self.sets[name], self.inherited[name] = flag, check, kept
        layout.setColumnStretch(2, 1)
        self.logger.debug("Assumptions form built (%s).", "inheriting" if inheritable else "defaults")

    ############################
    # Publicly Exposed Methods #
    ############################

    def set_values(self, level: Optional[UsageAssumptions], below: UsageAssumptions) -> None:
        """Show a level over the level below.

        Args:
            level (Optional[UsageAssumptions]): The assumptions set at this level, `None` for none.
            below (UsageAssumptions): The assumptions of the level below, layered.
        """
        values = level.model_dump() if level else {}
        if not below.set_names():
            self.logger.debug("The level below sets no assumption: the defaults of every assumption are shown.")
        for name, box in self.boxes.items():
            own = values.get(name)
            box.blockSignals(True)
            box.setValue(float(own) if own is not None else below.value(name))
            box.blockSignals(False)
            check = self.sets[name]
            if check.isEnabled():
                check.blockSignals(True)
                check.setChecked(own is not None)
                check.blockSignals(False)
                box.setEnabled(own is not None)
            self.inherited[name].setText(f"below: {below.value(name):g}")
        for name, flag in self.flags.items():
            own = values.get(name)
            flag.blockSignals(True)
            flag.setChecked(bool(own) if own is not None else below.flag(name))
            flag.blockSignals(False)
            check = self.sets[name]
            if check.isEnabled():
                check.blockSignals(True)
                check.setChecked(own is not None)
                check.blockSignals(False)
                flag.setEnabled(own is not None)
            self.inherited[name].setText(f"below: {'yes' if below.flag(name) else 'no'}")
        self.logger.debug("Assumptions form shows %d values set here.", len(level.set_names()) if level else 0)

    def values(self) -> UsageAssumptions:
        """Get the assumptions set at this level.

        Returns:
            UsageAssumptions: The assumptions ticked, the others `None` (kept from the level below).
        """
        numbers = {name: box.value() if self.sets[name].isChecked() else None for name, box in self.boxes.items()}
        flags = {name: flag.isChecked() if self.sets[name].isChecked() else None for name, flag in self.flags.items()}
        return UsageAssumptions.model_validate({**numbers, **flags})
