# Standard Library Imports.
from typing import NotRequired, TypedDict


class StorageSettingsValues(TypedDict):
    """The raw storage settings read from the environment, validated into `StorageSettings`.

    Attributes:
        url (NotRequired[str]): The database URL, given when set.
        pool_size (NotRequired[int]): The number of connections kept open, given when set.
        max_overflow (NotRequired[int]): The extra connections opened under load, given when set.
        batch_size (NotRequired[int]): The items written per statement batch, given when set.
        echo (bool): Whether every SQL statement is logged.
    """

    url: NotRequired[str]
    pool_size: NotRequired[int]
    max_overflow: NotRequired[int]
    batch_size: NotRequired[int]
    echo: bool
