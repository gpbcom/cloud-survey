# Standard Library Imports.
from datetime import date

# First Party Imports.
from storage.repositories.internals.companies.company_key import CompanyKey


class PatentWindowValues(CompanyKey):
    """The columns of a `patent_windows` row: a search over a span of priority dates.

    Attributes:
        query (str): The assignee searched.
        after (date): The first priority day searched.
        before (date): The last priority day searched.
        country (str): The office searched, empty for every office.
        expected (int): The publications the search announced.
        fetched (int): The publications read.
        status (str): The outcome of the search, as stored (an enumeration value).
    """

    query: str
    after: date
    before: date
    country: str
    expected: int
    fetched: int
    status: str
