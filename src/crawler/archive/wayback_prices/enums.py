from __future__ import annotations

# Standard Library Imports.
from enum import StrEnum, unique


@unique
class WaybackPriceMeta(StrEnum):
    """Enums representing the request meta of the Internet Archive price reads, and its values.

    Attributes:
        STAGE (str): Whether a capture index or a capture is read.
        TIMESTAMP (str): The timestamp of a capture.
        ORIGINAL (str): The URL captured.
        SERVICE (str): The service the page prices.
        PARSER (str): How the capture is read.
        UNTIL (str): The last day of the captures read.
        TARGET (str): The key of the prefix target a listing lists the pages of.
        LISTING (str): The stage of the listing of the pages under a prefix.
        INDEX (str): The stage of a capture index.
        CAPTURE (str): The stage of a capture.
    """

    STAGE = "wayback_stage"
    TIMESTAMP = "wayback_timestamp"
    ORIGINAL = "wayback_original"
    SERVICE = "wayback_service"
    PARSER = "wayback_parser"
    UNTIL = "wayback_until"
    TARGET = "wayback_target"
    LISTING = "listing"
    INDEX = "index"
    CAPTURE = "capture"
