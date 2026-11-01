# First Party Imports.
from storage.repositories.internals.companies.company_key import CompanyKey


class ReportedYearKey(CompanyKey):
    """The key of a `reported_years` row.

    Attributes:
        fiscal_year (int): The fiscal year.
    """

    fiscal_year: int
