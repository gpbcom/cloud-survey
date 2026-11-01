# Standard Library Imports.
from typing import TypedDict


class StorageVariables(TypedDict):
    """The environment variables holding the numeric storage settings, by setting.

    Attributes:
        pool_size (str): The variable of the number of connections kept open.
        max_overflow (str): The variable of the extra connections opened under load.
        batch_size (str): The variable of the items written per statement batch.
    """

    pool_size: str
    max_overflow: str
    batch_size: str
