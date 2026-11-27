from __future__ import annotations

# Standard Library Imports.
from decimal import Decimal, InvalidOperation
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Sequence, Tuple

# Third Party Imports.
from pydantic import JsonValue
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QAbstractSpinBox, QComboBox, QDoubleSpinBox, QLineEdit, QSpinBox, QWidget

# First Party Imports.
from gui.prices.profiles.items.concept_picker import ConceptPicker
from gui.widgets.compact_combo import CompactCombo
from models.cloud.enums import PriceModel, PriceTerm, PriceUnit


class UsageItemRow:
    """The editors of one item of a usage profile, one per column of the items table.

    Attributes:
        NONE (ClassVar[str]): What an empty optional choice shows (no family, no minimum).
        ANY (ClassVar[str]): What the empty operating system choice shows.
        DEFAULT_QUANTITY (ClassVar[float]): The quantity of a new item: one machine all month, in hours.
        QUANTITY_MAXIMUM (ClassVar[float]): The largest quantity typed.
        VCPU_MAXIMUM (ClassVar[int]): The largest vCPU minimum.
        MEMORY_MAXIMUM (ClassVar[float]): The largest memory minimum, in GiB.
        STORAGE_MAXIMUM (ClassVar[int]): The largest storage minimum, in GiB.
        KEPT (ClassVar[Tuple[str, ...]]): The fields of an item the row does not edit, written back as loaded (its
            usage drivers, its fallbacks and its optional flag: edited in the usage assumptions panel or the file).
        kept (Dict[str, JsonValue]): Those fields of the item loaded.
        label (QLineEdit): What the item stands for.
        concept (ConceptPicker): The service concept priced.
        family (QComboBox): The price family priced instead, if any.
        unit (QComboBox): The unit of the quantity.
        quantity (QDoubleSpinBox): The quantity per month.
        vcpu (QSpinBox): The least vCPU of a candidate price, 0 for none.
        memory (QDoubleSpinBox): The least memory of a candidate price, in GiB, 0 for none.
        storage (QSpinBox): The least storage of a candidate price, in GiB, 0 for none.
        os (QComboBox): The operating system or engine required, if any.
        model (QComboBox): The pricing model wanted.
        term (QComboBox): The commitment term wanted.
        logger (Logger): The row logger.

    Notes:
        Every editor but the label is a picker: the values offered are the stored concepts, the families and
        operating systems of `conf/prices/usage-profiles.yaml` and the enumerations of the prices. A value read
        from a stored item that is not offered is added to its picker, so that it is kept.
    """

    NONE: ClassVar[str] = "—"
    ANY: ClassVar[str] = "Any"
    DEFAULT_QUANTITY: ClassVar[float] = 730.0
    QUANTITY_MAXIMUM: ClassVar[float] = 1e12
    VCPU_MAXIMUM: ClassVar[int] = 4096
    MEMORY_MAXIMUM: ClassVar[float] = 65536.0
    STORAGE_MAXIMUM: ClassVar[int] = 10_000_000

    KEPT: ClassVar[Tuple[str, ...]] = ("usage", "fallbacks", "optional")

    def __init__(
        self,
        concepts: Sequence[str],
        families: Sequence[str],
        systems: Sequence[str],
        logger: Optional[Logger] = None,
    ) -> None:
        """Build the editors of a new item (one machine all month).

        Args:
            concepts (Sequence[str]): The concept names offered.
            families (Sequence[str]): The price families offered.
            systems (Sequence[str]): The operating systems and engines offered.
            logger (Optional[Logger]): The row logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.label = QLineEdit()
        self.label.setPlaceholderText("e.g. Web servers")
        self.concept = ConceptPicker(concepts, self.logger)
        self.family = self._choices([(self.NONE, None)] + [(family, family) for family in families])
        self.unit = self._choices([(unit.value, unit.value) for unit in PriceUnit])
        self.unit.setCurrentIndex(self.unit.findData(PriceUnit.HOUR.value))
        self.quantity = QDoubleSpinBox()
        self.quantity.setRange(0.0, self.QUANTITY_MAXIMUM)
        self.quantity.setDecimals(2)
        self.quantity.setGroupSeparatorShown(True)
        self.quantity.setValue(self.DEFAULT_QUANTITY)
        self.vcpu = QSpinBox()
        self.vcpu.setRange(0, self.VCPU_MAXIMUM)
        self.memory = QDoubleSpinBox()
        self.memory.setRange(0.0, self.MEMORY_MAXIMUM)
        self.memory.setDecimals(1)
        self.storage = QSpinBox()
        self.storage.setRange(0, self.STORAGE_MAXIMUM)
        self.storage.setGroupSeparatorShown(True)
        for spin in (self.quantity, self.vcpu, self.memory, self.storage):
            spin.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
            spin.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        for spin in (self.vcpu, self.memory, self.storage):
            spin.setSpecialValueText(self.NONE)
        self.os = self._choices([(self.ANY, None)] + [(system, system) for system in systems])
        self.model = self._choices([(model.value, model.value) for model in PriceModel])
        self.term = self._choices([(term.value, term.value) for term in PriceTerm])
        self.kept: Dict[str, JsonValue] = {}
        self.logger.debug("Editors of a usage item built.")

    ############################
    # Internal Helpers Methods #
    ############################

    def _choices(self, entries: List[Tuple[str, Optional[str]]]) -> QComboBox:
        """Build a picker.

        Args:
            entries (List[Tuple[str, Optional[str]]]): The text and the value of each choice.

        Returns:
            QComboBox: The picker, its first choice current.
        """
        box = CompactCombo(10, self.logger)
        box.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        for text, value in entries:
            box.addItem(text, value)
        return box

    def _pick(self, box: QComboBox, value: JsonValue) -> None:
        """Choose a value of a picker, added when it is not offered.

        Args:
            box (QComboBox): The picker.
            value (JsonValue): The value, `None` for the empty choice.
        """
        index = box.findData(value)
        if index < 0 and value is not None:
            self.logger.debug("The value %r is not offered: added to its picker.", value)
            box.addItem(str(value), str(value))
            index = box.count() - 1
        box.setCurrentIndex(max(index, 0))

    def _float(self, value: JsonValue) -> float:
        """Read a stored number.

        Args:
            value (JsonValue): The number, or its text.

        Returns:
            float: The number, 0 when it is missing or not one.
        """
        try:
            return float(Decimal(str(value))) if value is not None else 0.0
        except InvalidOperation:
            self.logger.warning("The stored number %r is not one: read as 0.", value)
            return 0.0

    def _number(self, value: float) -> str:
        """Write a typed number without trailing zeros.

        Args:
            value (float): The number.

        Returns:
            str: Its text, e.g. `1460` or `0.5`.
        """
        return f"{value:.2f}".rstrip("0").rstrip(".")

    ############################
    # Publicly Exposed Methods #
    ############################

    def widgets(self) -> List[QWidget]:
        """List the editors, in the order of the columns of the items table.

        Returns:
            List[QWidget]: The editors.
        """
        return [
            self.label,
            self.concept,
            self.family,
            self.unit,
            self.quantity,
            self.vcpu,
            self.memory,
            self.storage,
            self.os,
            self.model,
            self.term,
        ]

    def load(self, values: Dict[str, JsonValue]) -> None:
        """Show an item.

        Args:
            values (Dict[str, JsonValue]): The item, as dumped (`UsageItem.model_dump(mode="json")`) or as `raw`
                writes it.
        """
        minimums = values.get("minimums")
        least = minimums if isinstance(minimums, dict) else {}
        self.label.setText(str(values.get("label") or ""))
        concept = values.get("concept")
        self.concept.set_concept(str(concept) if concept else None)
        self._pick(self.family, values.get("family"))
        self._pick(self.unit, values.get("unit") or PriceUnit.HOUR.value)
        self.quantity.setValue(self._float(values.get("quantity")))
        self.vcpu.setValue(int(self._float(least.get("vcpu"))))
        self.memory.setValue(self._float(least.get("memory_gib")))
        self.storage.setValue(int(self._float(least.get("storage_gib"))))
        self._pick(self.os, values.get("os"))
        self._pick(self.model, values.get("model") or PriceModel.ON_DEMAND.value)
        self._pick(self.term, values.get("term") or PriceTerm.NONE.value)
        self.kept = {name: values[name] for name in self.KEPT if values.get(name) not in (None, [], False)}
        self.logger.debug("Usage item %r shown (%d fields kept as loaded).", values.get("label"), len(self.kept))

    def raw(self) -> Dict[str, JsonValue]:
        """Read the item typed, to be validated by `UsageItem`.

        Returns:
            Dict[str, JsonValue]: The raw item: the minimums set only (above 0), the empty choices `None`, the fields
                the row does not edit as loaded (`KEPT`).
        """
        minimums: Dict[str, JsonValue] = {}
        if self.vcpu.value():
            minimums["vcpu"] = str(self.vcpu.value())
        if self.memory.value():
            minimums["memory_gib"] = self._number(self.memory.value())
        if self.storage.value():
            minimums["storage_gib"] = str(self.storage.value())
        values: Dict[str, JsonValue] = {
            "label": self.label.text(),
            "concept": self.concept.concept(),
            "family": self.family.currentData(),
            "unit": self.unit.currentData(),
            "quantity": self._number(self.quantity.value()),
            "minimums": minimums,
            "os": self.os.currentData(),
            "model": self.model.currentData(),
            "term": self.term.currentData(),
            **self.kept,
        }
        return values
