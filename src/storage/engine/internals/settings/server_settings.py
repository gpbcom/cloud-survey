# Standard Library Imports.
from typing import TypedDict


class ServerSettings(TypedDict):
    """The session settings of every database connection.

    Attributes:
        application_name (str): The name of the application, shown by `pg_stat_activity`.
        jit (str): Whether the JIT compilation is on.
    """

    application_name: str
    jit: str
