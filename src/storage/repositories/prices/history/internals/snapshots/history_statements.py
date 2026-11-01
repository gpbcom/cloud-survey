# Standard Library Imports.
from typing import TypedDict


class HistoryStatements(TypedDict):
    """The statements of a snapshot merge, by step.

    Attributes:
        snapshot (str): Copies the snapshot into a temporary table.
        index (str): Indexes the temporary table.
        changed (str): Splits the archived rows the snapshot changed.
        new (str): Inserts the rows the history did not hold.
        missing (str): Ends the archived rows the snapshot no longer lists.
        joined (str): Joins a row inserted to the identical next one.
        clear (str): Removes the snapshot from the staging table.
    """

    snapshot: str
    index: str
    changed: str
    new: str
    missing: str
    joined: str
    clear: str
