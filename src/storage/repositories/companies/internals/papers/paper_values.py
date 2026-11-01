# Standard Library Imports.
from datetime import date
from typing import Optional, TypedDict


class PaperValues(TypedDict):
    """The columns of a `research_papers` row.

    Attributes:
        openalex_id (str): The OpenAlex identifier of the paper.
        doi (Optional[str]): The DOI, `None` when unknown.
        title (Optional[str]): The title, `None` when unknown.
        publication_year (Optional[int]): The publication year, `None` when unknown.
        publication_date (Optional[date]): The publication day, `None` when unknown.
        type (Optional[str]): The type of the work, `None` when unknown.
        venue (Optional[str]): The venue, `None` when unknown.
        language (Optional[str]): The language, `None` when unknown.
        cited_by_count (int): The citations the paper received.
        fwci (Optional[float]): The field-weighted citation impact, `None` when unknown.
        is_oa (bool): Whether the paper is open access.
        topic (Optional[str]): The main topic, `None` when unknown.
        source_url (Optional[str]): The address of the paper, `None` when unknown.
    """

    openalex_id: str
    doi: Optional[str]
    title: Optional[str]
    publication_year: Optional[int]
    publication_date: Optional[date]
    type: Optional[str]
    venue: Optional[str]
    language: Optional[str]
    cited_by_count: int
    fwci: Optional[float]
    is_oa: bool
    topic: Optional[str]
    source_url: Optional[str]
