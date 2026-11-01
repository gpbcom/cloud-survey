# Standard Library Imports.
from datetime import datetime
from typing import TypedDict


class LaunchDateParameters(TypedDict):
    """The bind parameters dating one product by its launch.

    Attributes:
        row_id (int): The identifier of the product.
        launched (datetime): Its launch, written as its added date.
        caveat (str): The caveat of the launch, as stored (an enumeration value).
    """

    row_id: int
    launched: datetime
    caveat: str
