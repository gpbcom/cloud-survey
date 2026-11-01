# Standard Library Imports.
from typing import TypedDict


class LabelStatusChange(TypedDict):
    """The new rule status of a label, for a batched update.

    Attributes:
        row_id (int): The identifier of the label.
        new_status (str): Its new status (a `LabelStatus` value).
    """

    row_id: int
    new_status: str
