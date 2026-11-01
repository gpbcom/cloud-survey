# First Party Imports.
from storage.repositories.internals.companies.company_key import CompanyKey


class PaperCompanyValues(CompanyKey):
    """The columns of a `paper_companies` row: a paper linked to a company.

    Attributes:
        openalex_id (str): The OpenAlex identifier of the paper.
    """

    openalex_id: str
