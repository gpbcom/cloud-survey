from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Tuple

# Third Party Imports.
from pydantic import JsonValue, ValidationError
from PyQt6 import sip
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

# First Party Imports.
from gui.prices.profiles.items.usage_item_table import UsageItemTable
from gui.prices.profiles.profile_catalog import ProfileCatalog
from models.cloud.enums import PriceOrigin
from models.cloud.prices.profiles.usage_profile import UsageProfile
from storage.exception import StorageError


class UsageProfileDialog(QDialog):
    """The form creating, changing or duplicating a usage profile: who runs it, and what it consumes per month.

    Attributes:
        SIZE (ClassVar[Tuple[int, int]]): The width and height the form opens at.
        MINIMUM_SIZE (ClassVar[Tuple[int, int]]): The smallest width and height of the form.
        COPY_SUFFIX (ClassVar[str]): What the name of a copy ends with.
        DESCRIPTION_HEIGHT (ClassVar[int]): The height of the description, about three lines.
        catalog (ProfileCatalog): The stored profiles, which writes the profile.
        original (Optional[UsageProfile]): The profile changed or copied, `None` for a new one.
        former (Optional[str]): The name of the profile changed (a new name renames it), `None` for a new profile or
            a copy.
        origin (PriceOrigin): Who wrote the profile changed (kept unless it is renamed), `user` for a new one or a
            copy.
        name_edit (QLineEdit): The name of the profile.
        segment_box (QComboBox): The kind of organization running it.
        employees_edit (QLineEdit): The size of that organization.
        description_edit (QPlainTextEdit): What the workload stands for.
        items (UsageItemTable): Its consumptions per month.
        add_button, duplicate_button, remove_button (QPushButton): Add an item, copy or remove the selected one.
        origin_label (QLabel): Whether the profile is a shipped one, and what a change of it means.
        error_label (QLabel): Why the profile cannot be saved, if it cannot.
        buttons (QDialogButtonBox): Save and Cancel.
        saved (Optional[UsageProfile]): The profile written, once the form is accepted.
        message (str): What was written, once the form is accepted.
        logger (Logger): The dialog logger.

    Notes:
        - The profile is validated by `UsageProfile` when the form is saved, each item by `UsageItem`, and every
          concept must be one of the stored concepts: an invalid form stays open with the reasons.
        - A valid profile is written on the storage thread (`ProfileCatalog.save`), the form closing once it is
          written: a name already taken keeps the form open with the error.
        - A changed profile is marked `edited`, so that the start-up never writes over it. A shipped profile keeps
          its origin, so that deleting it can be undone (Restore default profiles…), unless it is renamed: the
          profile under the new name is then one of a person, the shipped one deleted.
    """

    SIZE: ClassVar[Tuple[int, int]] = (1360, 680)
    MINIMUM_SIZE: ClassVar[Tuple[int, int]] = (960, 520)
    COPY_SUFFIX: ClassVar[str] = " (copy)"
    DESCRIPTION_HEIGHT: ClassVar[int] = 68

    def __init__(
        self,
        catalog: ProfileCatalog,
        profile: Optional[UsageProfile] = None,
        duplicate: bool = False,
        logger: Optional[Logger] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        """Build the form.

        Args:
            catalog (ProfileCatalog): The stored profiles, which writes the profile.
            profile (Optional[UsageProfile]): The profile changed or copied, `None` for a new one.
            duplicate (bool): Whether the profile is copied under a new name rather than changed.
            logger (Optional[Logger]): The dialog logger.
            parent (Optional[QWidget]): The parent window.
        """
        super().__init__(parent)
        self.logger = logger if logger else getLogger(__name__)
        self.catalog = catalog
        self.original = profile
        self.former: Optional[str] = profile.name if profile is not None and not duplicate else None
        self.origin = profile.origin if profile is not None and not duplicate else PriceOrigin.USER
        self.saved: Optional[UsageProfile] = None
        self.message = ""
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("e.g. Web shop for 50 people")
        self.name_edit.setMaxLength(120)
        self.name_edit.setToolTip("The name of the profile, unique (at most 120 characters)")
        self.segment_box = QComboBox()
        self.segment_box.setToolTip("The kind of organization running the workload (its submenu)")
        for segment, title in ProfileCatalog.SEGMENTS.items():
            self.segment_box.addItem(title, segment.value)
        self.segment_box.addItem(ProfileCatalog.OTHER, None)
        self.employees_edit = QLineEdit()
        self.employees_edit.setPlaceholderText("e.g. 10-50")
        self.employees_edit.setMaxLength(40)
        self.employees_edit.setToolTip("The size of that organization, in employees")
        self.description_edit = QPlainTextEdit()
        self.description_edit.setPlaceholderText("What the workload stands for, in plain words")
        self.description_edit.setFixedHeight(self.DESCRIPTION_HEIGHT)
        self.description_edit.setTabChangesFocus(True)
        self.items = UsageItemTable(catalog.concepts, catalog.families, catalog.operating_systems, self.logger)
        self.add_button = QPushButton("+  Add item")
        self.add_button.setToolTip("Add an item: one machine all month, to adjust")
        self.duplicate_button = QPushButton("Duplicate item")
        self.duplicate_button.setToolTip("Copy the selected item below it")
        self.remove_button = QPushButton("Remove item")
        self.remove_button.setToolTip("Remove the selected item")
        self.origin_label = QLabel()
        self.origin_label.setObjectName("muted")
        self.origin_label.setWordWrap(True)
        self.error_label = QLabel()
        self.error_label.setObjectName("warning")
        self.error_label.setWordWrap(True)
        self.error_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.add_button.clicked.connect(self.items.add_item)
        self.duplicate_button.clicked.connect(self.items.duplicate_item)
        self.remove_button.clicked.connect(self.items.remove_item)
        self._build_layout()
        self._fill(profile, duplicate)
        self.logger.debug("Usage profile form built (%s).", self.windowTitle())

    ############################
    # Internal Helpers Methods #
    ############################

    def _build_layout(self) -> None:
        """Lay the profile fields out on top, then its items and their buttons, then the error and the buttons."""
        header = QGridLayout()
        header.setHorizontalSpacing(10)
        header.setVerticalSpacing(8)
        fields: List[Tuple[str, QWidget]] = [
            ("&Name", self.name_edit),
            ("&Segment", self.segment_box),
            ("&Employees", self.employees_edit),
        ]
        for column, (text, widget) in enumerate(fields):
            label = QLabel(text)
            label.setBuddy(widget)
            label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            header.addWidget(label, 0, column * 2)
            header.addWidget(widget, 0, column * 2 + 1)
        description = QLabel("&Description")
        description.setBuddy(self.description_edit)
        description.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        header.addWidget(description, 1, 0)
        header.addWidget(self.description_edit, 1, 1, 1, 5)
        header.setColumnStretch(1, 3)
        header.setColumnStretch(3, 1)
        header.setColumnStretch(5, 1)
        title = QLabel("Consumptions per month")
        title.setObjectName("guideTitle")
        tools = QHBoxLayout()
        tools.setSpacing(6)
        tools.addWidget(title)
        tools.addStretch(1)
        for button in (self.add_button, self.duplicate_button, self.remove_button):
            tools.addWidget(button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)
        layout.addLayout(header)
        layout.addWidget(self.origin_label)
        layout.addSpacing(4)
        layout.addLayout(tools)
        layout.addWidget(self.items, 1)
        layout.addWidget(self.error_label)
        layout.addWidget(self.buttons)
        self.resize(*self.SIZE)
        self.setMinimumSize(*self.MINIMUM_SIZE)
        self.logger.debug("Usage profile form laid out.")

    def _copy_name(self, name: str) -> str:
        """Name a copy of a profile, not taken yet.

        Args:
            name (str): The name of the profile copied.

        Returns:
            str: `<name> (copy)`, numbered when that one is taken too.
        """
        base = name[: 120 - len(self.COPY_SUFFIX) - 3]
        candidate, number = f"{base}{self.COPY_SUFFIX}", 2
        while self.catalog.find(candidate) is not None:
            candidate = f"{base} (copy {number})"
            number += 1
        return candidate

    def _fill(self, profile: Optional[UsageProfile], duplicate: bool) -> None:
        """Show the profile changed or copied, or the fields of a new one (one item to adjust).

        Args:
            profile (Optional[UsageProfile]): The profile, `None` for a new one.
            duplicate (bool): Whether it is copied under a new name.
        """
        if profile is None:
            self.setWindowTitle("New usage profile")
            self.segment_box.setCurrentIndex(self.segment_box.count() - 1)
            self.items.add_item()
            self.origin_label.setText("A profile of your own: deleting it removes it for good.")
            return
        segment = profile.segment.value if profile.segment is not None else None
        self.segment_box.setCurrentIndex(max(self.segment_box.findData(segment), 0))
        self.employees_edit.setText(profile.employees)
        self.description_edit.setPlainText(profile.description)
        self.items.set_items(profile.items)
        if duplicate:
            self.setWindowTitle(f"Duplicate: {profile.name}")
            self.name_edit.setText(self._copy_name(profile.name))
            self.origin_label.setText(f"A copy of {profile.name}, saved as a profile of your own.")
            return
        self.setWindowTitle(f"Usage profile: {profile.name}")
        self.name_edit.setText(profile.name)
        if self.catalog.is_shipped(profile):
            self.origin_label.setText(
                "A default profile. Your changes are kept at every start, and Restore default profiles… "
                "(Prices > Usage profiles) brings its shipped version back."
            )
        else:
            self.origin_label.setText("A profile of your own: deleting it removes it for good.")

    def _reasons(self, error: ValidationError) -> str:
        """Explain why the profile typed is invalid.

        Args:
            error (ValidationError): The validation error of the profile.

        Returns:
            str: One line per invalid field, its item numbered from 1.
        """
        lines: List[str] = []
        for detail in error.errors():
            location = detail["loc"]
            where = (
                f"Item {int(location[1]) + 1}, {str(location[2]).replace('_', ' ')}"
                if len(location) >= 3 and location[0] == "items" and isinstance(location[1], int)
                else str(location[0] if location else "profile").replace("_", " ").capitalize()
            )
            lines.append(f"{where}: {detail['msg'].removeprefix('Value error, ')}")
        return "\n".join(lines)

    def _profile(self) -> Optional[UsageProfile]:
        """Read and check the profile typed, its errors shown when it is invalid.

        Returns:
            Optional[UsageProfile]: The profile, `None` when it is invalid.
        """
        name = " ".join(self.name_edit.text().split())
        unknown = self.items.unknown_concepts()
        problems: List[str] = [
            f"Item {number}: {text!r} is not a stored concept, pick one of the list." for number, text in unknown
        ]
        if not self.items.rows:
            problems.append("Add at least one item: a profile without consumption costs nothing.")
        if name and name != self.former and self.catalog.find(name) is not None:
            problems.append(f"A profile is already named {name}: choose another name.")
        values: Dict[str, JsonValue] = {
            "name": name,
            "segment": self.segment_box.currentData(),
            "employees": self.employees_edit.text(),
            "description": self.description_edit.toPlainText(),
            "items": list(self.items.raws()),
            "origin": (self.origin if name == self.former else PriceOrigin.USER).value,
            "edited": True,
        }
        try:
            profile = UsageProfile.model_validate(values)
        except ValidationError as e:
            problems.insert(0, self._reasons(e))
            profile = None
        if problems:
            self.logger.warning("The usage profile form is invalid: %s", " / ".join(problems))
            self.error_label.setText("\n".join(problems))
            return None
        return profile

    def _set_busy(self, busy: bool) -> None:
        """Freeze the form while the profile is written, or free it again.

        Args:
            busy (bool): Whether it is being written.
        """
        for button in self.buttons.buttons():
            button.setEnabled(not busy)
        for widget in (self.add_button, self.duplicate_button, self.remove_button, self.items):
            widget.setEnabled(not busy)

    def _on_saved(self, message: str) -> None:
        """Close the form once the profile is written (GUI thread).

        Args:
            message (str): What was written.
        """
        if sip.isdeleted(self):
            self.logger.debug("Usage profile form closed before its profile was written: %s", message)
            return
        self.message = message
        self.logger.info("Usage profile form saved: %s", message)
        super().accept()

    def _on_failed(self, error: StorageError) -> None:
        """Keep the form open with why the profile was not written (GUI thread).

        Args:
            error (StorageError): The error.
        """
        if sip.isdeleted(self):
            self.logger.warning("Usage profile form closed before its error was shown: %s", error)
            return
        self.saved = None
        self.logger.warning("The usage profile was not written: %s", error)
        self.error_label.setText(f"Not saved: {error}")
        self._set_busy(False)

    ############################
    # Publicly Exposed Methods #
    ############################

    def accept(self) -> None:
        """Write the profile when it is valid, else show why it is not and keep the form open (Qt override)."""
        profile = self._profile()
        if profile is None:
            return
        self.saved = profile
        self.error_label.setText("Saving…")
        self._set_busy(True)
        self.logger.debug("Writing the usage profile %s from the form.", profile.name)
        self.catalog.save(profile, self.former, self._on_saved, self._on_failed)
