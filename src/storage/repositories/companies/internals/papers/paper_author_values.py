# Standard Library Imports.
from typing import Optional

# First Party Imports.
from storage.internals.names.name_key import NameKey


class PaperAuthorValues(NameKey):
    """The columns of a `paper_authors` row.

    Attributes:
        openalex_id (str): The OpenAlex identifier of the paper.
        position (int): The rank of the author on the paper, from 0.
        author_id (Optional[str]): The OpenAlex identifier of the author, `None` when unknown.
        orcid (Optional[str]): The ORCID of the author, `None` when unknown.
        institutions (str): The institutions of the authorship, comma separated.
        company_affiliated (bool): Whether the author signed with the company.
    """

    openalex_id: str
    position: int
    author_id: Optional[str]
    orcid: Optional[str]
    institutions: str
    company_affiliated: bool
