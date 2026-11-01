# Standard Library Imports.
from datetime import date
from typing import Optional

# First Party Imports.
from storage.internals.names.name_key import NameKey


class InventorProfileChanges(NameKey):
    """The columns of an `inventor_profiles` row, its key aside.

    Attributes:
        publications (int): The publications of the inventor.
        families (int): The families of the inventor.
        first_priority (Optional[date]): The first priority day, `None` when unknown.
        last_priority (Optional[date]): The last priority day, `None` when unknown.
        companies (str): The companies of the inventor, comma separated.
        top_cpc (Optional[str]): The most frequent CPC classes, `None` when unknown.
        co_inventors (int): The distinct co-inventors.
        citations_received (int): The citations the inventor's publications received.
    """

    publications: int
    families: int
    first_priority: Optional[date]
    last_priority: Optional[date]
    companies: str
    top_cpc: Optional[str]
    co_inventors: int
    citations_received: int
