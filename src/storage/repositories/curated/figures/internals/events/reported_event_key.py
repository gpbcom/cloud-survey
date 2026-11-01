# First Party Imports.
from storage.repositories.internals.companies.company_key import CompanyKey


class ReportedEventKey(CompanyKey):
    """The key of a `reported_events` row: its company and rank.

    Attributes:
        position (int): The rank of the event among the company's events.
    """

    position: int
