# First Party Imports.
from storage.repositories.internals.companies.company_key import CompanyKey


class CompanyIdentifierKey(CompanyKey):
    """The key of a `company_identifiers` row.

    Attributes:
        kind (str): The kind of the identifier, as stored (an enumeration value).
        value (str): The identifier, e.g. a ticker.
    """

    kind: str
    value: str
