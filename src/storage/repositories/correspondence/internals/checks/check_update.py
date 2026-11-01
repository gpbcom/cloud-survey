# Standard Library Imports.
from datetime import datetime
from typing import Optional, TypedDict

# Third Party Imports.
from sqlalchemy import ColumnElement


class CheckUpdate(TypedDict):
    """The columns of a check recorded again.

    Attributes:
        fingerprint (ColumnElement[Optional[bytes]]): The content the match was made for.
        checked_at (ColumnElement[datetime]): When it was matched or tried (`now()`).
        llm_error (ColumnElement[Optional[str]]): Why the last attempt failed.
        llm_attempts (ColumnElement[int]): The failed attempts, incremented on a failure.
    """

    fingerprint: ColumnElement[Optional[bytes]]
    checked_at: ColumnElement[datetime]
    llm_error: ColumnElement[Optional[str]]
    llm_attempts: ColumnElement[int]
