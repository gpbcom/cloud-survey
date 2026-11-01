# Standard Library Imports.
from datetime import datetime

# Third Party Imports.
from sqlalchemy import ColumnElement

# First Party Imports.
from storage.repositories.companies.internals.patents.patent_update import PatentUpdate


class PatentDetailUpdate(PatentUpdate):
    """The columns an upsert of publication pages replaces.

    Attributes:
        family_id (ColumnElement[str]): The family of the page.
        abstract (ColumnElement[str]): The abstract of the page.
        claims (ColumnElement[int]): The number of claims of the page.
        detail_fetched_at (ColumnElement[datetime]): The time the page was read (`now()`).
    """

    family_id: ColumnElement[str]
    abstract: ColumnElement[str]
    claims: ColumnElement[int]
    detail_fetched_at: ColumnElement[datetime]
