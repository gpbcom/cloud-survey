from __future__ import annotations

# Standard Library Imports.
import json
from enum import StrEnum
from logging import Logger, getLogger
from types import NoneType, UnionType
from typing import ClassVar, Dict, List, Optional, Set, Tuple, Union, get_args, get_origin

# Third Party Imports.
from pydantic import BaseModel, JsonValue, TypeAdapter, ValidationError
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

# First Party Imports.
from gui.catalogues.rows.curated_row_model import CuratedRowValues
from models.curated.enums import RecordOrigin


class RowEditorDialog(QDialog):
    """The form creating or changing a row of a stored table (a curated catalogue, a price): one editor per field.

    Attributes:
        MINIMUM_SIZE (ClassVar[List[int]]): The smallest width and height of the form.
        HIDDEN (ClassVar[Set[str]]): The fields set by the editor, never typed: where the row comes from, whether a
            person changed it, when a resolver checked it.
        JSON_FIELDS (ClassVar[Set[str]]): The fields typed as JSON (the entry as its catalogue writes it).
        MAXIMUM (ClassVar[int]): The largest number a number field takes.
        model (type[BaseModel]): The model of the row, which validates the form.
        original (CuratedRowValues): The changed row, or the values a new row starts from.
        hidden (Set[str]): The fields never typed (`HIDDEN` by default): their original values are kept.
        json_fields (Set[str]): The fields typed as JSON (`JSON_FIELDS` by default).
        lines (Dict[str, QLineEdit]): The editors of the text fields.
        numbers (Dict[str, QSpinBox]): The editors of the number fields.
        choices (Dict[str, QComboBox]): The editors of the fields taking one of a list of values (an empty choice
            first for an optional field).
        texts (Dict[str, QPlainTextEdit]): The editors of the long texts and the JSON fields.
        error_label (QLabel): Why the form cannot be saved, if it cannot.
        buttons (QDialogButtonBox): Save and Cancel.
        result_values (Optional[CuratedRowValues]): The saved row, once the form is accepted.
        logger (Logger): The dialog logger.

    Notes:
        The row is validated by its model when the form is saved: an invalid form (or invalid JSON) stays open with
        the reason. A saved row of a model which records it is marked as changed by a person (`edited`, origin
        `user`), so that a seed or a crawl never writes over it. Whether the catalogue it belongs to stays valid is
        checked when it is written.
    """

    MINIMUM_SIZE: ClassVar[List[int]] = [640, 520]
    HIDDEN: ClassVar[Set[str]] = {"origin", "edited", "checked_at"}
    JSON_FIELDS: ClassVar[Set[str]] = {"body"}
    MAXIMUM: ClassVar[int] = 1_000_000

    def __init__(
        self,
        title: str,
        model: type[BaseModel],
        original: CuratedRowValues,
        logger: Optional[Logger] = None,
        hidden: Optional[Set[str]] = None,
        json_fields: Optional[Set[str]] = None,
    ) -> None:
        """Build the form.

        Args:
            title (str): The title of the window.
            model (type[BaseModel]): The model of the row.
            original (CuratedRowValues): The changed row, or the values a new row starts from.
            logger (Optional[Logger]): The dialog logger.
            hidden (Optional[Set[str]]): The fields never typed, `HIDDEN` when `None`.
            json_fields (Optional[Set[str]]): The fields typed as JSON, `JSON_FIELDS` when `None`.
        """
        super().__init__()
        self.logger = logger if logger else getLogger(__name__)
        self.model = model
        self.original = dict(original)
        self.hidden = set(self.HIDDEN if hidden is None else hidden)
        self.json_fields = set(self.JSON_FIELDS if json_fields is None else json_fields)
        self.result_values: Optional[CuratedRowValues] = None
        self.lines: Dict[str, QLineEdit] = {}
        self.numbers: Dict[str, QSpinBox] = {}
        self.choices: Dict[str, QComboBox] = {}
        self.texts: Dict[str, QPlainTextEdit] = {}
        self.setWindowTitle(title)
        self.setMinimumSize(*self.MINIMUM_SIZE)
        self.error_label = QLabel()
        self.error_label.setObjectName("warning")
        self.error_label.setWordWrap(True)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self._build_layout()
        self.logger.debug("Curated row form built (%s, %d fields).", model.__name__, len(model.model_fields))

    ############################
    # Internal Helpers Methods #
    ############################

    def _choice(self, annotation: Optional[type]) -> Tuple[Optional[type[StrEnum]], bool]:
        """Get the list of values a field takes, if it takes one of a list.

        Args:
            annotation (Optional[type]): The type of the field.

        Returns:
            Tuple[Optional[type[StrEnum]], bool]: Its enumeration (`None` when it takes any value), and whether it
                may be empty (an optional enumeration).
        """
        if isinstance(annotation, type) and issubclass(annotation, StrEnum):
            return annotation, False
        if get_origin(annotation) in (Union, UnionType):
            members = [member for member in get_args(annotation) if member is not NoneType]
            optional = len(members) < len(get_args(annotation))
            if len(members) == 1 and isinstance(members[0], type) and issubclass(members[0], StrEnum):
                return members[0], optional
        return None, False

    def _initial(self, name: str) -> JsonValue:
        """Get the value an editor starts from.

        Args:
            name (str): The field.

        Returns:
            JsonValue: The row's value, else the model's default (a new row), as dumped, `None` for a required one.
        """
        if name in self.original:
            return self.original[name]
        field = self.model.model_fields[name]
        if field.is_required():
            return None
        default = field.get_default(call_default_factory=True)
        self.logger.debug("The row has no %s: its editor starts from the default %r.", name, default)
        return TypeAdapter(type(default)).dump_python(default, mode="json") if default is not None else None

    def _build_layout(self) -> None:
        """Lay an editor per field out, filled with the row's values (the model's defaults for a new row)."""
        form = QFormLayout()
        for name, field in self.model.model_fields.items():
            if name in self.hidden:
                continue
            value = self._initial(name)
            annotation = field.annotation
            enumeration, optional = self._choice(annotation)
            widget: QWidget
            if name in self.json_fields or name == "note":
                editor = QPlainTextEdit()
                text = json.dumps(value, ensure_ascii=False, indent=2) if name in self.json_fields else value or ""
                editor.setPlainText(str(text))
                self.texts[name] = widget = editor
            elif enumeration is not None:
                box = QComboBox()
                if optional:
                    box.addItem("", None)
                for member in enumeration:
                    box.addItem(member.value, member.value)
                box.setCurrentIndex(max(box.findData(value), 0))
                self.choices[name] = widget = box
            elif annotation is int:
                spin = QSpinBox()
                spin.setRange(0, self.MAXIMUM)
                spin.setValue(value if isinstance(value, int) else 0)
                self.numbers[name] = widget = spin
            else:
                self.lines[name] = widget = QLineEdit(str(value) if value is not None else "")
            label = QLabel(name.replace("_", " ").capitalize())
            label.setToolTip(field.description or "")
            form.addRow(label, widget)
        layout = QVBoxLayout(self)
        layout.addLayout(form, 1)
        layout.addWidget(self.error_label)
        layout.addWidget(self.buttons)
        self.logger.debug("Row form laid out: %d fields typed, %d hidden.", form.rowCount(), len(self.hidden))

    def _whole(self, name: str, text: str) -> bool:
        """Tell whether a typed text is the whole number an optional whole number field takes.

        Args:
            name (str): The field.
            text (str): The text typed.

        Returns:
            bool: Whether the field takes a whole number (`Optional[int]`) and the text is one.
        """
        annotation = self.model.model_fields[name].annotation
        members = [member for member in get_args(annotation) if member is not NoneType]
        return members == [int] and text.lstrip("-").isdigit()

    def _values(self) -> CuratedRowValues:
        """Read the values of the form.

        Returns:
            CuratedRowValues: The row: the original one with the typed values, marked as changed by a person.

        Raises:
            ValueError: If a JSON field is not valid JSON.
        """
        values: CuratedRowValues = dict(self.original)
        for name, line in self.lines.items():
            text = line.text().strip()
            values[name] = int(text) if self._whole(name, text) else text or None
        for name, spin in self.numbers.items():
            values[name] = spin.value()
        for name, box in self.choices.items():
            values[name] = box.currentData()
        for name, editor in self.texts.items():
            text = editor.toPlainText().strip()
            if name in self.json_fields:
                values[name] = json.loads(text)
            else:
                values[name] = text or None
        if "edited" in self.model.model_fields:
            values["edited"] = True
        if "origin" in self.model.model_fields:
            values["origin"] = RecordOrigin.USER.value
        self.logger.debug("Curated row form read: %d values of %s.", len(values), self.model.__name__)
        return values

    ############################
    # Publicly Exposed Methods #
    ############################

    def accept(self) -> None:
        """Save the form when it is valid, else show why it is not and keep it open (Qt override)."""
        try:
            row = self.model.model_validate(self._values())
        except json.JSONDecodeError as e:
            self.logger.warning("The curated row form holds invalid JSON: %s", e)
            self.error_label.setText(f"Invalid JSON: {e}")
            return
        except ValidationError as e:
            reasons = "; ".join(f"{'.'.join(map(str, error['loc']))}: {error['msg']}" for error in e.errors())
            self.logger.warning("The curated row form is invalid: %s", reasons)
            self.error_label.setText(reasons)
            return
        self.result_values = row.model_dump(mode="json")
        self.logger.info("Curated row form saved (%s).", self.model.__name__)
        super().accept()
