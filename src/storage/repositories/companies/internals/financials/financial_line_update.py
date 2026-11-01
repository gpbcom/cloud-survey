# Standard Library Imports.
from datetime import date

# Third Party Imports.
from sqlalchemy import ColumnElement

# First Party Imports.
from storage.repositories.internals.measures.measure_update import MeasureUpdate


class FinancialLineUpdate(MeasureUpdate):
    """The columns an upsert of statement lines replaces.

    Attributes:
        currency (ColumnElement[str]): The currency of the row written.
        concept (ColumnElement[str]): The concept of the row written.
        form (ColumnElement[str]): The form of the row written.
        fiscal_year (ColumnElement[int]): The fiscal year of the row written.
        fiscal_period (ColumnElement[str]): The fiscal period of the row written.
        filed (ColumnElement[date]): The filing day of the row written.
        note (ColumnElement[str]): The note of the row written.
    """

    currency: ColumnElement[str]
    concept: ColumnElement[str]
    form: ColumnElement[str]
    fiscal_year: ColumnElement[int]
    fiscal_period: ColumnElement[str]
    filed: ColumnElement[date]
    note: ColumnElement[str]
