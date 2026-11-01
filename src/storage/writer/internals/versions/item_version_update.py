# Standard Library Imports.
from typing import TypedDict

# Third Party Imports.
from pydantic import JsonValue
from sqlalchemy import ColumnElement


class ItemVersionUpdate(TypedDict):
    """The columns of a version written again by its crawl.

    Attributes:
        fingerprint (ColumnElement[bytes]): The hash of its content fields (the inserted one).
        content (ColumnElement[JsonValue]): Its content (the inserted one).
    """

    fingerprint: ColumnElement[bytes]
    content: ColumnElement[JsonValue]
