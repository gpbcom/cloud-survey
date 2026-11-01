# Standard Library Imports.
from datetime import datetime
from typing import TypedDict

# Third Party Imports.
from sqlalchemy import ColumnElement


class ResearcherUpdate(TypedDict):
    """The columns an upsert of researcher profiles replaces.

    Attributes:
        name (ColumnElement[str]): The name of the row written.
        orcid (ColumnElement[str]): The ORCID of the row written.
        works_count (ColumnElement[int]): The works of the row written.
        cited_by_count (ColumnElement[int]): The citations of the row written.
        h_index (ColumnElement[int]): The h-index of the row written.
        institution (ColumnElement[str]): The institution of the row written.
        current_affiliation (ColumnElement[bool]): The current affiliation of the row written.
        affiliation_years (ColumnElement[int]): The affiliation years of the row written.
        source_url (ColumnElement[str]): The address of the row written.
        fetched_at (ColumnElement[datetime]): The time of the write (`now()`).
    """

    name: ColumnElement[str]
    orcid: ColumnElement[str]
    works_count: ColumnElement[int]
    cited_by_count: ColumnElement[int]
    h_index: ColumnElement[int]
    institution: ColumnElement[str]
    current_affiliation: ColumnElement[bool]
    affiliation_years: ColumnElement[int]
    source_url: ColumnElement[str]
    fetched_at: ColumnElement[datetime]
