# Standard Library Imports.
from typing import TypedDict

# First Party Imports.
from models.cloud.enums import PriceOrigin


class HistoryRevision(TypedDict):
    """The changes making a row with history (a price, a free offer) a new row written by a person.

    Attributes:
        id (None): No identifier: the row is inserted.
        valid_from (None): No start: it is set when written.
        valid_to (None): No end: the row is current.
        origin (PriceOrigin): Who wrote it: a person.
        edited (bool): Whether a person changed it (always true).
        fingerprint (str): The hash of its fields.
    """

    id: None
    valid_from: None
    valid_to: None
    origin: PriceOrigin
    edited: bool
    fingerprint: str
