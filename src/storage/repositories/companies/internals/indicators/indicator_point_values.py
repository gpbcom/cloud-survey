# Standard Library Imports.
from typing import Optional

# First Party Imports.
from storage.repositories.companies.internals.indicators.indicator_point_key import IndicatorPointKey


class IndicatorPointValues(IndicatorPointKey):
    """The columns of a `company_indicators` row.

    Attributes:
        value (float): The value.
        unit (str): The unit of the value, as stored (an enumeration value).
        currency (Optional[str]): The three-letter currency code, `None` for a value without currency.
        value_usd (Optional[float]): The value in US dollars, `None` when it has no currency or no rate.
        inputs (str): The inputs the value was computed from.
    """

    value: float
    unit: str
    currency: Optional[str]
    value_usd: Optional[float]
    inputs: str
