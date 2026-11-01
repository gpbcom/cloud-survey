# Standard Library Imports.
from datetime import date
from typing import Optional, TypedDict


class PatentCitationValues(TypedDict):
    """The columns of a `patent_citations` row.

    Attributes:
        publication_number (str): The citing or cited publication stored.
        other (str): The other publication.
        kind (str): The direction of the citation, as stored (an enumeration value).
        examiner (bool): Whether an examiner cited it.
        other_priority_date (Optional[date]): The priority day of the other publication, `None` when unknown.
        other_publication_date (Optional[date]): The publication day of the other publication, `None` when unknown.
        other_assignee (Optional[str]): The assignee of the other publication, `None` when unknown.
        other_title (Optional[str]): The title of the other publication, `None` when unknown.
    """

    publication_number: str
    other: str
    kind: str
    examiner: bool
    other_priority_date: Optional[date]
    other_publication_date: Optional[date]
    other_assignee: Optional[str]
    other_title: Optional[str]
