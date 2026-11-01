# Standard Library Imports.
from typing import TypedDict

# Third Party Imports.
from sqlalchemy import ColumnElement


class ProductIdUpdate(TypedDict):
    """The column of a price link linked again.

    Attributes:
        product_id (ColumnElement[int]): The new product (the inserted one).
    """

    product_id: ColumnElement[int]
