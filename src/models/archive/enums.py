from __future__ import annotations

# Standard Library Imports.
from enum import StrEnum, unique


@unique
class ArchiveMatch(StrEnum):
    """Enums representing how an archived target is looked up in the Internet Archive.

    Attributes:
        EXACT (str): One URL: its captures are counted month by month.
        PREFIX (str): Every URL starting with it: the distinct URLs captured are listed, each with its earliest
            capture.
    """

    EXACT = "exact"
    PREFIX = "prefix"


@unique
class ArchiveKind(StrEnum):
    """Enums representing what an archived target holds, which tells how its captures can be read back.

    Attributes:
        PAGE (str): A pricing web page (HTML tables or text).
        API (str): A price API answering JSON.
        FILES (str): Price files (CSV, JSON or JavaScript price lists).
        SOURCE (str): A price source the live crawler reads with a reader of its own (an API, a calculator's data, a
            price page): its captures are replayed through that reader, so their prices have the live keys.
    """

    PAGE = "page"
    API = "api"
    FILES = "files"
    SOURCE = "source"


@unique
class ArchiveParser(StrEnum):
    """Enums representing how a capture of an archived target is read back into prices.

    Attributes:
        PAGE (str): The live page reader: the price tables of the page, or its text without table.
        AWS_EC2_SCRIPT (str): The EC2 price script of the former AWS pricing pages (`callback({...})`, 2014-2018),
            one price per region, instance size and system, with its vCPU and memory.
    """

    PAGE = "page"
    AWS_EC2_SCRIPT = "aws-ec2-script"


@unique
class ArchiveName(StrEnum):
    """Enums representing the web archives the past prices are read from.

    Attributes:
        WAYBACK (str): The Internet Archive's Wayback Machine.
        COMMON_CRAWL (str): Common Crawl, whose monthly crawls are indexed by URL and stored as WARC files.
    """

    WAYBACK = "wayback"
    COMMON_CRAWL = "common-crawl"


@unique
class BackfillArchive(StrEnum):
    """Enums representing the archives the price history backfill reads (`CRAWLER_TARGET` of the backfill).

    Attributes:
        AWS (str): The AWS Price List archive (every version of the offers).
        WAYBACK (str): The Internet Archive captures of the pricing pages.
        SOURCES (str): The Internet Archive captures of the live price sources, replayed by the live crawlers.
        COMMON_CRAWL (str): The Common Crawl captures of the pricing pages and of the live price sources.
    """

    AWS = "aws"
    WAYBACK = "wayback"
    SOURCES = "sources"
    COMMON_CRAWL = "common-crawl"
