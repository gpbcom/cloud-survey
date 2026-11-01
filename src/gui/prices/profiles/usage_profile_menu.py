from __future__ import annotations

# Standard Library Imports.
from functools import partial
from logging import Logger, getLogger
from typing import ClassVar, Optional

# Third Party Imports.
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QMenu, QMessageBox, QWidget

# First Party Imports.
from gui.prices.profiles.profile_catalog import ProfileCatalog
from gui.prices.profiles.usage_profile_dialog import UsageProfileDialog
from models.cloud.prices.profiles.usage_profile import UsageProfile


class UsageProfileMenu(QMenu):
    """The Usage profiles menu: create a profile, view, change, copy or delete one of a segment, restore the defaults.

    Attributes:
        DIALOG (ClassVar[type[UsageProfileDialog]]): The form of a profile.
        EDITED_MARK (ClassVar[str]): What follows the name of a profile a person changed.
        catalog (ProfileCatalog): The stored profiles.
        logger (Logger): The menu logger.

    Notes:
        The menu is built again whenever the profiles are read again (`ProfileCatalog.changed`): one submenu per
        segment holding profiles, in the order of `ProfileCatalog.SEGMENTS`, those of no segment under Other.
    """

    DIALOG: ClassVar[type[UsageProfileDialog]] = UsageProfileDialog
    EDITED_MARK: ClassVar[str] = "  ✎"

    def __init__(
        self, catalog: ProfileCatalog, logger: Optional[Logger] = None, parent: Optional[QWidget] = None
    ) -> None:
        """Build the menu from the profiles read, and follow their changes.

        Args:
            catalog (ProfileCatalog): The stored profiles.
            logger (Optional[Logger]): The menu logger.
            parent (Optional[QWidget]): The window holding the menu, the parent of its dialogs.
        """
        super().__init__("&Usage profiles", parent)
        self.logger = logger if logger else getLogger(__name__)
        self.catalog = catalog
        self.setToolTipsVisible(True)
        self.catalog.changed.connect(self.rebuild)
        self.rebuild()

    ############################
    # Internal Helpers Methods #
    ############################

    def _add_profile(self, menu: QMenu, profile: UsageProfile) -> None:
        """Add the submenu of a profile: view or change it, copy it, delete it.

        Args:
            menu (QMenu): The submenu of its segment.
            profile (UsageProfile): The profile.
        """
        title = f"{profile.name}{self.EDITED_MARK if profile.edited else ''}"
        submenu = menu.addMenu(title)
        if submenu is None:
            return
        submenu.setToolTipsVisible(True)
        action = submenu.menuAction()
        if action is not None:
            changed = " Changed by a person." if profile.edited else ""
            size = f" {profile.employees} employees." if profile.employees else ""
            action.setToolTip(f"{profile.description}{size}{changed}".strip())
            action.setData(profile.name)
        entries = (
            ("View / edit…", "Show the profile and its items, and change them", self.edit_profile),
            ("Duplicate…", "Copy the profile under a new name, to adapt it", self.duplicate_profile),
            ("Delete…", "Delete the profile and its cached costs", self.delete_profile),
        )
        for text, tooltip, slot in entries:
            entry = submenu.addAction(text)
            if entry is not None:
                entry.setToolTip(tooltip)
                entry.triggered.connect(partial(slot, profile.name))

    def _dialog(self, profile: Optional[UsageProfile], duplicate: bool) -> None:
        """Open the form of a profile, which writes it (the menu follows once the profiles are read again).

        Args:
            profile (Optional[UsageProfile]): The profile changed or copied, `None` for a new one.
            duplicate (bool): Whether it is copied.
        """
        dialog = self.DIALOG(self.catalog, profile, duplicate, self.logger, self.parentWidget())
        if dialog.exec():
            self.logger.debug("Usage profile form saved: %s", dialog.message)
        else:
            self.logger.debug("Usage profile form cancelled.")

    ############################
    # Publicly Exposed Methods #
    ############################

    def rebuild(self) -> None:
        """Build the menu again from the profiles read."""
        for former in self.findChildren(QMenu, options=Qt.FindChildOption.FindDirectChildrenOnly):
            former.deleteLater()
        self.clear()
        new = self.addAction("New profile…")
        if new is not None:
            new.setToolTip("Create a usage profile: who runs the workload, and what it consumes per month")
            new.triggered.connect(self.new_profile)
        self.addSeparator()
        groups = self.catalog.by_segment()
        for title, profiles in groups:
            menu = self.addMenu(f"{title}  ({len(profiles)})")
            if menu is None:
                continue
            menu.setToolTipsVisible(True)
            for profile in profiles:
                self._add_profile(menu, profile)
        if not groups:
            empty = self.addAction("No profile yet" if self.catalog.loaded else "Reading the profiles…")
            if empty is not None:
                empty.setEnabled(False)
        self.addSeparator()
        restore = self.addAction("Restore default profiles…")
        if restore is not None:
            restore.setToolTip("Bring the shipped profiles back as conf/prices/usage-profiles.yaml writes them")
            restore.triggered.connect(self.restore_defaults)
        self.logger.debug(
            "Usage profiles menu built: %d profiles in %d segments.", len(self.catalog.profiles), len(groups)
        )

    def new_profile(self) -> None:
        """Create a profile from the form."""
        self.logger.debug("New usage profile requested.")
        self._dialog(None, False)

    def edit_profile(self, name: str) -> None:
        """Show a profile in the form, to change it.

        Args:
            name (str): Its name.
        """
        profile = self.catalog.find(name)
        if profile is None:
            self.logger.warning("No usage profile %s to edit.", name)
            return
        self._dialog(profile, False)

    def duplicate_profile(self, name: str) -> None:
        """Copy a profile under a new name, from the form.

        Args:
            name (str): The name of the profile copied.
        """
        profile = self.catalog.find(name)
        if profile is None:
            self.logger.warning("No usage profile %s to duplicate.", name)
            return
        self._dialog(profile, True)

    def delete_profile(self, name: str) -> None:
        """Delete a profile, once confirmed.

        Args:
            name (str): Its name.
        """
        profile = self.catalog.find(name)
        if profile is None:
            self.logger.warning("No usage profile %s to delete.", name)
            return
        restorable = (
            " It is a default profile: Restore default profiles… brings it back."
            if self.catalog.is_shipped(profile)
            else " It is a profile of your own: it cannot be brought back."
        )
        answer = QMessageBox.question(
            self.parentWidget() or self,
            "Delete the usage profile",
            f"Delete the usage profile {name} and its cached costs?{restorable}",
        )
        if answer != QMessageBox.StandardButton.Yes:
            self.logger.debug("Deletion of the usage profile %s cancelled.", name)
            return
        self.logger.info("Deleting the usage profile %s.", name)
        self.catalog.remove(name)

    def restore_defaults(self) -> None:
        """Bring the shipped profiles back, deleted or changed, once confirmed."""
        answer = QMessageBox.question(
            self.parentWidget() or self,
            "Restore the default profiles",
            "Bring back the default profiles that were deleted and undo the changes made to them? "
            "Your own profiles are kept.",
        )
        if answer != QMessageBox.StandardButton.Yes:
            self.logger.debug("Restoration of the default usage profiles cancelled.")
            return
        self.logger.info("Restoring the default usage profiles.")
        self.catalog.restore()
