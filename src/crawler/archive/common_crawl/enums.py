from __future__ import annotations

# Standard Library Imports.
from enum import StrEnum, unique


@unique
class CommonCrawlParameter(StrEnum):
    """Enums representing the query parameters of a Common Crawl URL index.

    Attributes:
        URL (str): The URL, or URL prefix, looked up.
        MATCH_TYPE (str): `exact` or `prefix`.
        OUTPUT (str): The answer format.
        FIELDS (str): The fields of each capture returned.
        FILTER (str): A field filter (`=field:value` equal, `~field:text` containing).
        LIMIT (str): The most captures returned.
    """

    URL = "url"
    MATCH_TYPE = "matchType"
    OUTPUT = "output"
    FIELDS = "fl"
    FILTER = "filter"
    LIMIT = "limit"


@unique
class CommonCrawlField(StrEnum):
    """Enums representing the fields of a Common Crawl capture and of a crawl, and the values of the queries.

    Attributes:
        ID (str): The crawl identifier, e.g. `CC-MAIN-2024-10`.
        CDX_API (str): The URL index of a crawl.
        TIMESTAMP (str): The capture time, `YYYYMMDDhhmmss`.
        URL (str): The URL captured.
        STATUS (str): The HTTP status of the capture.
        DIGEST (str): The hash of the captured content.
        LENGTH (str): The length of the compressed WARC record.
        OFFSET (str): The offset of the WARC record in its file.
        FILENAME (str): The WARC file holding the record.
        JSON (str): The JSON answer format (one capture per line).
        STATUS_OK (str): The filter keeping the successful captures.
        URL_CONTAINS (str): The filter keeping the URLs containing a text, formatted with it.
    """

    ID = "id"
    CDX_API = "cdx-api"
    TIMESTAMP = "timestamp"
    URL = "url"
    STATUS = "status"
    DIGEST = "digest"
    LENGTH = "length"
    OFFSET = "offset"
    FILENAME = "filename"
    JSON = "json"
    STATUS_OK = "=status:200"
    URL_CONTAINS = "~url:{text}"


@unique
class CommonCrawlMeta(StrEnum):
    """Enums representing the request meta of the Common Crawl reads, and its values.

    Attributes:
        STAGE (str): Whether the crawl list, a URL index or a WARC record is read.
        CRAWL (str): The crawl a URL index or a record belongs to.
        API (str): The URL index of that crawl.
        MATCH (str): How the target is looked up.
        TARGET (str): The key of the target surveyed (provider and target).
        COLLECTIONS (str): The stage of the crawl list.
        INDEX (str): The stage of a URL index.
        FOLLOW_INDEX (str): The stage of the URL index of a page a capture leads to.
    """

    STAGE = "commoncrawl_stage"
    CRAWL = "commoncrawl_crawl"
    API = "commoncrawl_api"
    MATCH = "commoncrawl_match"
    TARGET = "commoncrawl_target"
    COLLECTIONS = "collections"
    INDEX = "index"
    FOLLOW_INDEX = "follow-index"


@unique
class WarcHeader(StrEnum):
    """Enums representing the WARC and HTTP headers read from a Common Crawl record, and their values.

    Attributes:
        WARC_TYPE (str): The kind of the record.
        RESPONSE (str): The record of an HTTP response.
        CONTENT_LENGTH (str): The length of the record's block.
        TRUNCATED (str): Set when Common Crawl cut a payload over its size limit.
        TRANSFER_ENCODING (str): How the HTTP body was sent.
        CONTENT_ENCODING (str): How the HTTP body was compressed.
        CHUNKED (str): The chunked transfer encoding.
        GZIP (str): The gzip content encoding.
        DEFLATE (str): The deflate content encoding.
        RANGE (str): The request header asking for a byte range of a WARC file.
    """

    WARC_TYPE = "warc-type"
    RESPONSE = "response"
    CONTENT_LENGTH = "content-length"
    TRUNCATED = "warc-truncated"
    TRANSFER_ENCODING = "transfer-encoding"
    CONTENT_ENCODING = "content-encoding"
    CHUNKED = "chunked"
    GZIP = "gzip"
    DEFLATE = "deflate"
    RANGE = "Range"
