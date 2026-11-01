# Standard Library Imports.
from typing import TypedDict


class SourceValues(TypedDict):
    """A text source column: the source a stock price model lacks, written beside it, and that of the rows having one.

    Attributes:
        source (str): Where the row comes from, as stored (an enumeration value).
    """

    source: str
