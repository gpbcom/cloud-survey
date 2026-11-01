# Standard Library Imports.
from typing import Optional, TypedDict


class SourceLabelValues(TypedDict):
    """The values of a new `source_labels` row.

    Attributes:
        key (str): The normalized key of the label.
        text (str): Its text, as the providers write it.
        language (str): Its language (a `Language` value).
        name_en (Optional[str]): Its English name, `None` until translated.
        name_key (Optional[str]): The normalized key of its English name.
        name_source (Optional[str]): What gave its English name (a `NameSource` value).
        status (str): Its status (a `LabelStatus` value).
        status_source (str): What gave its status (a `NameSource` value).
    """

    key: str
    text: str
    language: str
    name_en: Optional[str]
    name_key: Optional[str]
    name_source: Optional[str]
    status: str
    status_source: str
