# Standard Library Imports.
from datetime import date
from typing import Optional

# First Party Imports.
from storage.repositories.companies.internals.financials.financial_line_key import FinancialLineKey


class FinancialLineValues(FinancialLineKey):
    """The columns of a `company_financials` row.

    Attributes:
        value (float): The figure.
        currency (Optional[str]): The three-letter currency code, `None` for a figure without currency.
        concept (str): The concept the line was read from.
        form (Optional[str]): The form of the filing, `None` when unknown.
        fiscal_year (Optional[int]): The fiscal year, `None` when unknown.
        fiscal_period (Optional[str]): The fiscal period, `None` when unknown.
        filed (Optional[date]): The day of the filing, `None` when unknown.
        source_url (Optional[str]): The address of the filing, `None` when unknown.
        note (Optional[str]): A note on the line, `None` when there is none.
    """

    value: float
    currency: Optional[str]
    concept: str
    form: Optional[str]
    fiscal_year: Optional[int]
    fiscal_period: Optional[str]
    filed: Optional[date]
    source_url: Optional[str]
    note: Optional[str]
