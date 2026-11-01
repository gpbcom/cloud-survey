# Standard Library Imports.
from datetime import date

from storage.internals.sources.source_values import SourceValues

# First Party Imports.
from storage.repositories.internals.companies.company_key import CompanyKey


class FinancialLineKey(CompanyKey, SourceValues):
    """The key of a `company_financials` row: its company, line, period end, granularity and source.

    Attributes:
        metric (str): The line, as stored (an enumeration value).
        period_end (date): The last day of the period.
        granularity (str): The period length, as stored (an enumeration value).
    """

    metric: str
    period_end: date
    granularity: str
