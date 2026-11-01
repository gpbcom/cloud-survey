# Third Party Imports.
from sqlalchemy import ColumnElement

# First Party Imports.
from storage.repositories.internals.measures.measure_update import MeasureUpdate


class MarketShareUpdate(MeasureUpdate):
    """The columns an upsert of market shares replaces.

    Attributes:
        company (ColumnElement[str]): The company of the row written.
        estimate (ColumnElement[bool]): Whether the row written is an estimate.
    """

    company: ColumnElement[str]
    estimate: ColumnElement[bool]
