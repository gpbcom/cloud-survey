# Standard Library Imports.
from typing import List, TypedDict


class CompanyScopeParameters(TypedDict):
    """The parameters of the yearly figures of some companies or every one.

    Attributes:
        all_companies (bool): Whether every company is read (the companies are then ignored).
        companies (List[str]): The companies read.
    """

    all_companies: bool
    companies: List[str]
