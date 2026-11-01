# Standard Library Imports.
from typing import TypedDict


class SqlParameters(TypedDict):
    """The bind parameters of an SQL statement, by name.

    Notes:
        - It declares no parameter: each statement's parameters are a TypedDict of their own, which the helpers
          running any statement take as `SqlParameters` (a TypedDict with more keys still is one).
    """
