# Standard Library Imports.
from datetime import date
from typing import Optional, TypedDict


class PatentValues(TypedDict):
    """The columns of a `patents` row written from a search.

    Attributes:
        publication_number (str): The publication, e.g. `US1234567B2`.
        country (str): The office of the publication (its first two letters).
        title (Optional[str]): The title, `None` when unknown.
        assignee (Optional[str]): The first assignee, `None` when unknown.
        priority_date (Optional[date]): The priority day, `None` when unknown.
        filing_date (Optional[date]): The filing day, `None` when unknown.
        publication_date (Optional[date]): The publication day, `None` when unknown.
        grant_date (Optional[date]): The grant day, `None` while not granted.
        source_url (Optional[str]): The address of the publication, `None` when unknown.
    """

    publication_number: str
    country: str
    title: Optional[str]
    assignee: Optional[str]
    priority_date: Optional[date]
    filing_date: Optional[date]
    publication_date: Optional[date]
    grant_date: Optional[date]
    source_url: Optional[str]
