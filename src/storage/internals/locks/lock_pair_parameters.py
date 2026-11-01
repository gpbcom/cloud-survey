# Standard Library Imports.
from typing import TypedDict


class LockPairParameters(TypedDict):
    """The parameters of a two-key advisory lock: `pg_advisory_lock(:first, :second)`.

    Attributes:
        first (int): The first lock key.
        second (int): The second lock key.
    """

    first: int
    second: int
