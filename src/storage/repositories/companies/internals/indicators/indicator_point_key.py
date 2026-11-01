# Standard Library Imports.
from datetime import date

# First Party Imports.
from storage.repositories.internals.companies.company_key import CompanyKey


class IndicatorPointKey(CompanyKey):
    """The key of a `company_indicators` row: its company, indicator, period end and granularity.

    Attributes:
        indicator (str): The indicator, as stored (an enumeration value).
        period_end (date): The last day of the period.
        granularity (str): The period length, as stored (an enumeration value).
    """

    indicator: str
    period_end: date
    granularity: str
