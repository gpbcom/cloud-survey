from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, List, Optional, Sequence

# Third Party Imports.
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QComboBox, QCompleter

# First Party Imports.
from gui.widgets.compact_combo import CompactCombo


class ConceptPicker(CompactCombo):
    """Picks the service concept an item of a usage profile prices: type a few letters, pick one of the list.

    Attributes:
        CONTENTS (ClassVar[int]): The number of characters the closed box is sized for.
        PLACEHOLDER (ClassVar[str]): What the empty box says.
        concepts (List[str]): The concept names offered.
        search (QCompleter): Suggests the names containing the text typed, case ignored.
        logger (Logger): The picker logger.

    Notes:
        The box is editable only to search: a text that is not a concept of the list is refused by the profile
        form when it is saved. An empty box names no concept (the item then names a price family).
    """

    CONTENTS: ClassVar[int] = 22
    PLACEHOLDER: ClassVar[str] = "Type to search a concept"

    def __init__(self, concepts: Sequence[str], logger: Optional[Logger] = None) -> None:
        """Build the picker, empty.

        Args:
            concepts (Sequence[str]): The concept names offered.
            logger (Optional[Logger]): The picker logger.
        """
        super().__init__(self.CONTENTS, logger if logger else getLogger(__name__))
        self.concepts: List[str] = list(concepts)
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.addItem("", None)
        for concept in self.concepts:
            self.addItem(concept, concept)
        line = self.lineEdit()
        if line is not None:
            line.setPlaceholderText(self.PLACEHOLDER)
        self.search = QCompleter(self.concepts, self)
        self.search.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.search.setFilterMode(Qt.MatchFlag.MatchContains)
        self.search.setMaxVisibleItems(12)
        self.setCompleter(self.search)
        self.setToolTip("The service concept priced (Correspondences tab): type to search, then pick one")
        self.logger.debug("Concept picker built with %d concepts.", len(self.concepts))

    ############################
    # Publicly Exposed Methods #
    ############################

    def concept(self) -> Optional[str]:
        """Get the concept chosen.

        Returns:
            Optional[str]: The text of the box, `None` when it is empty.
        """
        text = self.currentText().strip()
        return text or None

    def set_concept(self, concept: Optional[str]) -> None:
        """Choose a concept, kept even when it is not one of the list (a concept renamed since).

        Args:
            concept (Optional[str]): The concept, `None` for none.
        """
        index = self.findData(concept) if concept else 0
        if index < 0 and concept:
            self.logger.warning("The concept %r is no longer stored: kept as typed.", concept)
            self.addItem(concept, concept)
            index = self.count() - 1
        self.setCurrentIndex(max(index, 0))

    def is_known(self) -> bool:
        """Tell whether the box is empty or names a concept of the list.

        Returns:
            bool: Whether the text can be saved (always, when no concept could be read).
        """
        concept = self.concept()
        return concept is None or not self.concepts or concept in self.concepts
