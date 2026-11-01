# Standard Library Imports.
from typing import TypedDict


class AdvisoryLockParameters(TypedDict):
    """The parameters of a two-key advisory lock taken by namespace: `pg_advisory_xact_lock(:kind, :key)`.

    Attributes:
        kind (int): The lock namespace (the kind of data locked).
        key (int): The lock key within the namespace.
    """

    kind: int
    key: int
