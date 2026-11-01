# Standard Library Imports.
from typing import Optional

# First Party Imports.
from storage.internals.names.name_key import NameKey
from storage.repositories.internals.companies.company_key import CompanyKey


class ResearcherValues(CompanyKey, NameKey):
    """The columns of a `researcher_profiles` row.

    Attributes:
        author_id (str): The OpenAlex identifier of the researcher.
        orcid (Optional[str]): The ORCID, `None` when unknown.
        works_count (int): The works of the researcher.
        cited_by_count (int): The citations the researcher received.
        h_index (Optional[int]): The h-index, `None` when unknown.
        institution (Optional[str]): The last known institution, `None` when unknown.
        current_affiliation (bool): Whether the company is the researcher's last known institution.
        affiliation_years (int): The years the profile lists the company.
        source_url (Optional[str]): The address of the profile, `None` when unknown.
    """

    author_id: str
    orcid: Optional[str]
    works_count: int
    cited_by_count: int
    h_index: Optional[int]
    institution: Optional[str]
    current_affiliation: bool
    affiliation_years: int
    source_url: Optional[str]
