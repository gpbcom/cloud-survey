# Standard Library Imports.
from typing import List

# First Party Imports.
from storage.repositories.curated.internals.companies.company_filter import CompanyFilter


class CompanyIdentifierFilter(CompanyFilter):
    """The companies and statuses kept by a listing of the company identifiers.

    Attributes:
        status (List[str]): The statuses kept, every one when empty.
    """

    status: List[str]
