# Standard Library Imports.
from typing import List, TypedDict


class TablePrefixes(TypedDict):
    """The prefixes of the `CREATE TABLE` of a staging table.

    Attributes:
        prefixes (List[str]): The words before `TABLE` (`UNLOGGED`).
    """

    prefixes: List[str]
