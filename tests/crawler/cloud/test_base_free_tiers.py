from __future__ import annotations

import re
from decimal import Decimal
from typing import Dict, Optional, Tuple

import pytest
from scrapling.parser import Selector

from crawler.cloud.base import BaseCloudCrawler
from models.cloud.enums import CloudProvider, FreeTierKind, PriceSourceKind, PriceUnit

Allowance = Tuple[Optional[Decimal], Optional[PriceUnit], Optional[str], Optional[str]]


class FreeCrawler(BaseCloudCrawler):
    """Concrete crawler reading free offers with the helpers of the base class."""

    name = "free-crawler"


@pytest.fixture
def crawler() -> FreeCrawler:
    crawler = FreeCrawler()
    crawler.use_prices(CloudProvider.SCALEWAY, {}, 2.0)
    return crawler


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1,000,000 free requests per month", (Decimal(1_000_000), PriceUnit.REQUEST, "requests", "month")),
        ("28 hours per day of F1 instances.", (Decimal(28), PriceUnit.HOUR, "hours", "day")),
        ("1 TiB of querying per month.", (Decimal(1024), PriceUnit.GIB, "TiB", "month")),
        ("Up to 400,000 GB-seconds of compute time", (Decimal(400_000), PriceUnit.GIB_SECOND, "GB-seconds", None)),
        ("50K units of text per month", (Decimal(50_000), PriceUnit.UNIT, "units", "month")),
        ("2 million characters", (Decimal(2_000_000), PriceUnit.CHARACTER, "characters", None)),
        ("1 000 000 запросов", (Decimal(1_000_000), PriceUnit.REQUEST, None, None)),
        ("10 GB×hour of function execution", (Decimal(10), PriceUnit.GIB_HOUR, "GB×hour", None)),
        ("720 vCore hours", (Decimal(720), PriceUnit.VCPU_HOUR, "vCore hours", None)),
        ("30 GB-months standard persistent disk", (Decimal(30), PriceUnit.GIB_MONTH, "GB-months", None)),
        ("200 MB of data storage", (Decimal(200) / Decimal(1024), PriceUnit.GIB, "MB", None)),
        (".5 GB storage per app", (Decimal("0.5"), PriceUnit.GIB, "GB", None)),
        ("from 10 to 50 Always Free groups", (Decimal(10), None, None, None)),
        ("14 days or 300 GB, whichever ends first", (Decimal(300), PriceUnit.GIB, "GB", None)),
        ("a 90-day instance", (None, None, None, None)),
        ("Unlimited", (None, None, None, None)),
    ],
)
def test_a_free_quantity_is_read_with_its_unit_and_period(crawler: FreeCrawler, text: str, expected: Allowance) -> None:
    quantity, unit, written, period = crawler._free_allowance(text)

    assert (quantity, unit, period) == (expected[0], expected[1], expected[3])
    if expected[2] is not None:
        assert written == expected[2]


@pytest.mark.parametrize(
    ("text", "days"),
    [
        ("a 12-month free trial", 360),
        ("valid for 30 days", 30),
        ("valid for a period of one (1) month", 30),
        ("Get the one-month free trial", 30),
        ("Бонус на срок 60 дней", 60),
        ("no duration", None),
    ],
)
def test_a_duration_is_read_in_days(crawler: FreeCrawler, text: str, days: Optional[int]) -> None:
    assert crawler._free_duration(text) == days


def test_a_key_drops_the_digits_and_numbers_its_repeats(crawler: FreeCrawler) -> None:
    seen: Dict[str, int] = {}

    first = crawler._free_key(seen, "App Engine", "1 GB of outbound data transfer per day.")
    second = crawler._free_key(seen, "App Engine", "2 GB of outbound data transfer per day.")

    assert first == "app-engine/gb-of-outbound-data-transfer-per-day"
    assert second == f"{first}-2"
    assert crawler._free_slug("1,000") == "offer"


def test_an_offer_reads_its_quantity_from_its_text(crawler: FreeCrawler) -> None:
    offer = crawler._free_offer(
        {
            "free_key": "functions",
            "service": "Functions",
            "kind": FreeTierKind.ALWAYS_FREE,
            "source_url": "https://example.com/free",
            "source_kind": PriceSourceKind.PAGE,
        },
        "1 million requests per month",
    )

    assert offer is not None
    assert offer.provider is CloudProvider.SCALEWAY
    assert (offer.quantity, offer.unit, offer.period) == (Decimal(1_000_000), PriceUnit.REQUEST, "month")
    assert offer.conditions == "1 million requests per month"


def test_a_credit_reads_its_amount_currency_and_duration(crawler: FreeCrawler) -> None:
    credit = crawler._free_credit(
        "$300 in free Welcome credit which is valid for 90 days",
        {"source_url": "https://example.com/free", "source_kind": PriceSourceKind.DOCS},
    )

    assert credit is not None
    assert (credit.free_key, credit.service, credit.kind) == ("account/credit", "account", FreeTierKind.CREDIT)
    assert (credit.quantity, credit.currency, credit.duration_days) == (Decimal(300), "USD", 90)


def test_a_credit_without_amount_is_none(crawler: FreeCrawler) -> None:
    assert crawler._free_credit("a free credit", {"source_url": "https://example.com/free"}) is None


def test_a_page_credit_is_read_from_the_first_text_found(crawler: FreeCrawler) -> None:
    page = Selector("<html><body><p>Get <b>€200</b> free credits for one month.</p></body></html>")
    texts = (re.compile(r"€\s?\d+ free credits for \w+ month"), re.compile(r"€\s?\d+"))

    fields: Dict[str, str] = {"source_url": "https://example.com/free", "source_kind": PriceSourceKind.PAGE.value}

    credit = crawler._page_credit(page, texts, dict(fields))

    assert credit is not None
    assert (credit.quantity, credit.currency, credit.duration_days) == (Decimal(200), "EUR", 30)
    assert crawler._page_credit(Selector("<p>Nothing</p>"), texts, dict(fields)) is None
