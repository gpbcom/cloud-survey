# First Party Imports.
from storage.repositories.internals.companies.company_key import CompanyKey


class PatentCompanyValues(CompanyKey):
    """The columns of a `patent_companies` row: a publication found by a company's search.

    Attributes:
        publication_number (str): The publication.
        query (str): The assignee searched.
    """

    publication_number: str
    query: str
