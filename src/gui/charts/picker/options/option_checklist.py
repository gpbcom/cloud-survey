from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import Dict, FrozenSet, List, Optional

# Third Party Imports.
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import QMenu, QToolButton

# First Party Imports.
from gui.charts.picker.options.option_combo import ComboOption


class OptionChecklist(QToolButton):
    """Drop-down list of chart options ticked one or several at a time, the blocked ones disabled with the reason.

    Attributes:
        changed (pyqtSignal): Emitted after each change of the ticked options by the user.
        menu_list (QMenu): The options, one checkable action each.
        actions_by_value (Dict[str, QAction]): The action of each option, by value.
        labels (Dict[str, str]): The label of each option, by value.
        ticked (List[str]): The values of the ticked options, in the order they were ticked.
        exclusive (bool): Whether one option only is ticked at a time (a combo box).
        replacing (FrozenSet[str]): The options which replace the ticked ones instead of being added to them.
        logger (Logger): The list logger.

    Notes:
        - Ticked several at a time (a line chart drawing several metrics), the first option ticked comes first: the
          others are added after it, and the last one cannot be unticked (a chart draws at least one metric).
        - An option which cannot be added to the ticked ones but can be shown alone (e.g. a fifth unit) replaces
          them, as its tooltip says.
        - Exclusive, the list behaves like a combo box: ticking an option unticks the other one.
        - Long lists are split in titled sections (e.g. the company indicators by family), and an option may explain
          itself in its tooltip (when it is not blocked).
    """

    changed = pyqtSignal()

    def __init__(self, name: str, logger: Optional[Logger] = None) -> None:
        """Build an empty list.

        Args:
            name (str): What the list chooses, for the screen readers.
            logger (Optional[Logger]): The list logger.
        """
        super().__init__()
        self.logger = logger if logger else getLogger(__name__)
        self.setObjectName("optionChecklist")
        self.setAccessibleName(name)
        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.menu_list = QMenu(self)
        self.menu_list.setToolTipsVisible(True)
        self.setMenu(self.menu_list)
        self.actions_by_value: Dict[str, QAction] = {}
        self.labels: Dict[str, str] = {}
        self.ticked: List[str] = []
        self.exclusive = True
        self.replacing: FrozenSet[str] = frozenset()

    ############################
    # Internal Helpers Methods #
    ############################

    def _show_ticked(self) -> None:
        """Tick the actions of the ticked options and name them on the button."""
        for value, action in self.actions_by_value.items():
            action.setChecked(value in self.ticked)
        first = self.labels.get(self.ticked[0], self.ticked[0]) if self.ticked else ""
        more = f" + {len(self.ticked) - 1}" if len(self.ticked) > 1 else ""
        self.setText(f"{first}{more} ▾")
        self.setToolTip(", ".join(self.labels.get(value, value) for value in self.ticked))

    def _on_triggered(self, value: str) -> None:
        """Tick or untick an option picked by the user, and report the change.

        Args:
            value (str): The value of the option.
        """
        if self.exclusive or value in self.replacing:
            if self.ticked == [value]:
                self.logger.debug("Option %s of %s already ticked alone.", value, self.accessibleName())
                self._show_ticked()
                return
            self.ticked = [value]
        elif value in self.ticked:
            if len(self.ticked) == 1:
                self.logger.warning("The last option of %s cannot be unticked.", self.accessibleName())
                self._show_ticked()
                return
            self.ticked = [ticked for ticked in self.ticked if ticked != value]
        else:
            self.ticked = [*self.ticked, value]
        self.logger.info("Options ticked in %s: %s.", self.accessibleName(), ", ".join(self.ticked))
        self._show_ticked()
        self.changed.emit()

    ############################
    # Publicly Exposed Methods #
    ############################

    def set_options(
        self,
        options: List[ComboOption],
        ticked: List[str],
        exclusive: bool = True,
        replacing: FrozenSet[str] = frozenset(),
        headers: Optional[Dict[str, str]] = None,
        tips: Optional[Dict[str, str]] = None,
    ) -> None:
        """Show options, without emitting a change.

        Args:
            options (List[ComboOption]): The value, label and blocking reason (`None` when it can be chosen) of each
                option.
            ticked (List[str]): The values of the ticked options, the first one first.
            exclusive (bool): Whether one option only is ticked at a time.
            replacing (FrozenSet[str]): The options replacing the ticked ones instead of being added to them.
            headers (Optional[Dict[str, str]]): The title of the section starting at an option, by option value.
            tips (Optional[Dict[str, str]]): What an option is (its tooltip when it is not blocked), by option value.
        """
        self.logger.debug(
            "Showing %d options in %s, %s ticked.", len(options), self.accessibleName(), ", ".join(ticked) or "none"
        )
        self.menu_list.clear()
        self.actions_by_value, self.labels = {}, {}
        self.exclusive, self.replacing = exclusive, replacing
        for value, label, reason in options:
            if headers and value in headers:
                self.menu_list.addSection(headers[value])
            action = self.menu_list.addAction(label)
            if action is None:
                self.logger.error("No action could be added for the option %s of %s.", value, self.accessibleName())
                continue
            action.setCheckable(True)
            action.setEnabled(reason is None or value in replacing)
            tip = reason if reason is not None else (tips or {}).get(value)
            if tip:
                action.setToolTip(tip)
            action.triggered.connect(lambda checked, picked=value: self._on_triggered(picked))
            self.actions_by_value[value] = action
            self.labels[value] = label
        offered = [value for value in ticked if value in self.actions_by_value]
        if options and not offered:
            self.logger.warning("No ticked option is offered in %s: the first option is shown.", self.accessibleName())
            offered = [options[0][0]]
        self.ticked = offered[:1] if exclusive else offered
        self._show_ticked()

    def value(self) -> str:
        """Get the value of the first ticked option.

        Returns:
            str: The value, empty without option.
        """
        return self.ticked[0] if self.ticked else ""

    def values(self) -> List[str]:
        """Get the values of the ticked options.

        Returns:
            List[str]: The values, the first one ticked first.
        """
        return list(self.ticked)

    def trigger(self, value: str) -> None:
        """Pick an option as the user would (tick it, untick it, or replace the ticked ones).

        Args:
            value (str): The value of the option.
        """
        action = self.actions_by_value.get(value)
        if action is None or not action.isEnabled():
            self.logger.warning("The option %s of %s cannot be picked.", value, self.accessibleName())
            return
        self._on_triggered(value)
