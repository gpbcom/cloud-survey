# Standard Library Imports.
from typing import TypedDict


class CompanyKey(TypedDict):
    """The key of a row of one company: a curated company profile or reported company.

    Attributes:
        company (str): The company, as named in the chronology.

    Notes:
        - The rows of a company with more key columns derive from it.
    """

    company: str
