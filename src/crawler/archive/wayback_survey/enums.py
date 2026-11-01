from __future__ import annotations

# Standard Library Imports.
from enum import StrEnum, unique


@unique
class CdxParameter(StrEnum):
    """Enums representing the query parameters of the Internet Archive's capture index (CDX) API.

    Attributes:
        URL (str): The URL, or URL prefix, looked up.
        MATCH_TYPE (str): `exact` or `prefix`.
        OUTPUT (str): The answer format.
        FIELDS (str): The fields of each capture returned.
        FILTER (str): A field filter, e.g. the HTTP status.
        COLLAPSE (str): Keep one capture per group of adjacent captures sharing a field prefix.
        LIMIT (str): The most captures returned.
    """

    URL = "url"
    MATCH_TYPE = "matchType"
    OUTPUT = "output"
    FIELDS = "fl"
    FILTER = "filter"
    COLLAPSE = "collapse"
    LIMIT = "limit"


@unique
class CdxField(StrEnum):
    """Enums representing the CDX fields read, and the values of the query.

    Attributes:
        TIMESTAMP (str): The capture time, `YYYYMMDDhhmmss`.
        ORIGINAL (str): The URL captured.
        URLKEY (str): The canonical key of the URL.
        JSON (str): The JSON answer format.
        STATUS_OK (str): The filter keeping the successful captures.
        MONTH (str): The collapse keeping one capture per month (6 digits of the timestamp).
        DIGEST (str): The collapse keeping a capture only when its content differs from the one before.
        ORIGINAL_CONTAINS (str): The filter keeping the URLs containing a text, formatted with it.
    """

    TIMESTAMP = "timestamp"
    ORIGINAL = "original"
    URLKEY = "urlkey"
    JSON = "json"
    STATUS_OK = "statuscode:200"
    MONTH = "timestamp:6"
    DIGEST = "digest"
    ORIGINAL_CONTAINS = "original:.*{text}.*"


@unique
class SurveyMeta(StrEnum):
    """Enums representing the request meta of a survey request: the target it looks up.

    Attributes:
        PROVIDER (str): The provider of the target.
        URL (str): The target URL.
        MATCH (str): How it is looked up.
        KIND (str): What it holds.
        CONTAINS (str): The text its URLs must contain.
    """

    PROVIDER = "archive_provider"
    URL = "archive_url"
    MATCH = "archive_match"
    KIND = "archive_kind"
    CONTAINS = "archive_contains"
