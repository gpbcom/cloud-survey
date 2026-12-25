from __future__ import annotations

import asyncio
import logging
import os
import uuid
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Awaitable, Callable, Dict, List, Tuple, Union
from unittest.mock import AsyncMock, MagicMock, patch

import asyncpg
import pytest
from pydantic import JsonValue, ValidationError
from scrapling.spiders import Request, Response
from sqlalchemy import text
from sqlalchemy.engine import make_url

from analytics.pricing.file_loader import PricingFileLoader
from conf import USAGE_ASSUMPTIONS_PATH
from conf.env_file_loader import EnvFileLoader
from crawler.cloud.base import BaseCloudCrawler
from crawler.companies.catalog_loader import CompaniesCatalogLoader
from crawler.metrics.catalog_loader import CollectorCatalogLoader
from crawler.tls.ca_bundle import CaBundle
from curated.bundle.catalogs import BundleCatalogs
from gui.paging.identified_row import IdentifiedRow
from gui.paging.page.paged_table_model import PagedTableModel
from gui.storage_bridge.storage_loop import StorageLoop
from models.cloud.dated_item import DatedItem
from models.cloud.enums import (
    CloudProvider,
    DateCaveat,
    DateSource,
    DeliveryMethod,
    MarketPlayer,
    MarketRegion,
    MarketSegment,
    PricingPolicy,
    SoftwareCategory,
)
from models.cloud.launch.catalog import LaunchCatalog
from models.cloud.prices.profiles.item_usage import ItemUsage
from models.cloud.prices.profiles.usage_assumptions import UsageAssumptions
from models.cloud.prices.profiles.usage_item import UsageItem
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.cloud.products.catalogue import CloudCatalogue
from models.cloud.products.product import CloudProduct
from models.cloud.software.marketplace import CloudMarketplace
from models.cloud.software.marketplace_software import MarketplaceSoftware
from models.companies.catalog.companies import CompaniesCatalog
from models.companies.concepts.financial_concepts import FinancialConcepts
from models.compounding.config.compounding_config import CompoundingConfig
from models.compounding.data.compounding_data import CompoundingData
from models.compounding.data.dated_product import DatedProduct
from models.compounding.data.year_value import YearValue
from models.compounding.enums import ValueOrigin
from models.configuration.storage.settings import StorageSettings
from models.drivers.collectors.collector_catalog import CollectorCatalog
from models.history.chronology import Chronology
from models.markets.catalog.markets import MarketsCatalog
from models.markets.field_check import RawValue
from models.pricing.assumptions.assumption_set import AssumptionSet
from models.pricing.finops.provider_discount import ProviderDiscount
from models.pricing.finops.sustained_use_rule import SustainedUseRule
from models.pricing.optimise.offer_candidate import OfferCandidate
from models.stats.market_report import MarketReport
from models.storage.enums import StorageTable
from scripts.migrate_database import DatabaseMigrator
from storage.storage import Storage

# The GUI tests run headless.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

FIXTURES_DIR = Path(__file__).parent / "fixtures"
CRAWLED_AT = datetime(2026, 10, 16, 7, 24, tzinfo=UTC)
# The PostgreSQL server of the `db` tests (`uv run install-stack --test`): without it they are skipped.
TEST_DATABASE_VARIABLE = "STORAGE_TEST_DATABASE_URL"
STORAGE_TABLES = ", ".join(StorageTable)


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--live", action="store_true", help="Run the live tests, which crawl the real websites.")


def pytest_collection_modifyitems(config: pytest.Config, items: List[pytest.Item]) -> None:
    if config.getoption("--live"):
        return
    skip_live = pytest.mark.skip(reason="Live test: run it with `pytest --live`.")
    for item in items:
        if item.get_closest_marker("live"):
            item.add_marker(skip_live)


@pytest.fixture(autouse=True)
def isolated_ca_bundle(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Write the merged CA bundle of the crawlers in the test folder, and restore the variables it installs."""
    cache_file = tmp_path / "ca-bundle.pem"
    monkeypatch.setattr(CaBundle, "CACHE_FILE", cache_file)
    for variable in (*CaBundle.INSTALLED_VARIABLES, CaBundle.SOURCES_VARIABLE):
        monkeypatch.setenv(variable, os.environ.get(variable, ""))
    return cache_file


@pytest.fixture(autouse=True)
def no_language_model(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Unset the language model keys and settings, and hide the project's `.env`: no test ever calls a paid model."""
    for variable in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "CRAWLER_LLM_CONFIG"):
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setenv(EnvFileLoader.PATH_VARIABLE, str(tmp_path / "absent.env"))


@pytest.fixture(autouse=True)
def stealth_session_cls(request: pytest.FixtureRequest) -> Iterator[MagicMock]:
    """Replace the stealth browser session so no test ever touches a real browser, except the live tests."""
    if request.node.get_closest_marker("live"):
        yield MagicMock()
        return
    with patch("crawler.cloud.base.AsyncStealthySession", autospec=True) as mock_cls:
        yield mock_cls


@pytest.fixture(autouse=True)
def bundled_launches(request: pytest.FixtureRequest) -> Iterator[MagicMock]:
    """Give the catalogue crawlers an empty launch dates catalogue (set its `launches` return value to curate some)."""
    if request.node.get_closest_marker("live"):
        yield MagicMock()
        return
    with patch("crawler.cloud.base.BundleCatalogs", autospec=True) as catalogs_cls:
        catalogs_cls.return_value.launches.return_value = LaunchCatalog()
        yield catalogs_cls


@pytest.fixture(autouse=True)
def dated_source(request: pytest.FixtureRequest) -> Iterator[MagicMock]:
    """Make the dated sources of the catalogue crawlers answer HTTP 404 (set `get` to serve pages), offline."""
    if request.node.get_closest_marker("live"):
        yield MagicMock()
        return
    with patch("crawler.cloud.base.AsyncFetcher") as fetcher:
        fetcher.get = AsyncMock(return_value=MagicMock(status=404))
        yield fetcher


@pytest.fixture
def make_response() -> Callable[[str, str], Response]:
    """Build an offline scrapling response from a fixture file of `tests/fixtures/crawler`."""

    def build(url: str, fixture: str) -> Response:
        content = (FIXTURES_DIR / "crawler" / fixture).read_bytes()
        return Response(url=url, content=content, status=200, reason="OK", cookies={}, headers={}, request_headers={})

    return build


@pytest.fixture(scope="session")
def metric_catalog() -> CollectorCatalog:
    """The shipped catalogue of where each provider is found at the metric sources (`conf/metrics/collectors.yaml`)."""
    return CollectorCatalogLoader().load()


@pytest.fixture
def metric_page() -> Callable[[str, str, Dict[str, JsonValue]], Response]:
    """Build an offline response from a recorded document of `tests/fixtures/metrics`, with its request meta."""

    def build(url: str, fixture: str, meta: Dict[str, JsonValue]) -> Response:
        content = (FIXTURES_DIR / "metrics" / fixture).read_bytes()
        return Response(
            url=url, content=content, status=200, reason="OK", cookies={}, headers={}, request_headers={}, meta=meta
        )

    return build


@pytest.fixture(scope="session")
def markets_catalog() -> MarketsCatalog:
    """The shipped markets catalogue (the curated bundle), checked against the chronology."""
    return BundleCatalogs().markets()


@pytest.fixture(scope="session")
def markets_chronology() -> Chronology:
    """The shipped chronology naming the companies of the markets catalogue."""
    return BundleCatalogs().chronology()


@pytest.fixture
def market_page() -> Callable[[str, str, Dict[str, JsonValue]], Response]:
    """Build an offline response from a recorded document of `tests/fixtures/markets`, with its request meta."""

    def build(url: str, fixture: str, meta: Dict[str, JsonValue]) -> Response:
        content = (FIXTURES_DIR / "markets" / fixture).read_bytes()
        return Response(
            url=url, content=content, status=200, reason="OK", cookies={}, headers={}, request_headers={}, meta=meta
        )

    return build


@pytest.fixture
def price_page() -> Callable[[str, str, Dict[str, JsonValue]], Response]:
    """Build an offline response from a recorded price source of `tests/fixtures/prices`, with its request meta."""

    def build(url: str, fixture: str, meta: Dict[str, JsonValue]) -> Response:
        content = (FIXTURES_DIR / "prices" / fixture).read_bytes()
        return Response(
            url=url, content=content, status=200, reason="OK", cookies={}, headers={}, request_headers={}, meta=meta
        )

    return build


@pytest.fixture(scope="session")
def companies_catalog() -> CompaniesCatalog:
    """The shipped companies catalogue (the curated bundle), checked against the chronology."""
    return BundleCatalogs().companies()


@pytest.fixture(scope="session")
def financial_concepts() -> FinancialConcepts:
    """The shipped mapping of the statement lines (the `concepts` block of `conf/settings.yaml`)."""
    return CompaniesCatalogLoader().concepts()


@pytest.fixture
def company_page() -> Callable[..., Response]:
    """Build an offline response from a recorded document of `tests/fixtures/companies`, with its meta and status."""

    def build(url: str, fixture: str, meta: Dict[str, JsonValue], status: int = 200) -> Response:
        content = (FIXTURES_DIR / "companies" / fixture).read_bytes() if fixture else b""
        return Response(
            url=url, content=content, status=status, reason="OK", cookies={}, headers={}, request_headers={}, meta=meta
        )

    return build


@pytest.fixture
def crawl_page() -> Callable[[BaseCloudCrawler, Response], Awaitable[List[Union[Dict[str, JsonValue], Request]]]]:
    """Collect everything a crawler yields for a page: the products and the follow-up requests."""

    async def crawl(crawler: BaseCloudCrawler, response: Response) -> List[Union[Dict[str, JsonValue], Request]]:
        return [result async for result in crawler.parse(response)]

    return crawl


@pytest.fixture
def pricing_payload() -> Dict[str, JsonValue]:
    """A valid raw pricing policy, as it would come out of a scraper."""
    return {
        "pricing_policy": PricingPolicy.BY_RESOURCE.value,
        "free_limit": 10.0,
        "amount": 0.25,
        "currency": "EUR",
    }


@pytest.fixture
def product_payload(pricing_payload: Dict[str, JsonValue]) -> Dict[str, JsonValue]:
    """A valid raw cloud product, as it would come out of a scraper."""
    return {
        "name": "Object Storage",
        "description": "S3 compatible object storage.",
        "pricing_policy": [pricing_payload],
    }


@pytest.fixture
def plain_formatter_payload() -> Dict[str, JsonValue]:
    """The `plain` formatter of `logging_config_payload`."""
    return {"format": "%(levelname)s - %(message)s"}


@pytest.fixture
def console_handler_payload() -> Dict[str, JsonValue]:
    """The `console` handler of `logging_config_payload`."""
    return {"class": "logging.StreamHandler", "formatter": "plain", "stream": "ext://sys.stdout"}


@pytest.fixture
def file_handler_payload(tmp_path: Path) -> Dict[str, JsonValue]:
    """The `file` handler of `logging_config_payload`."""
    return {
        "class": "logging.handlers.RotatingFileHandler",
        "formatter": "plain",
        "filename": str(tmp_path / "app.log"),
        "maxBytes": 1024,
        "backupCount": 2,
    }


@pytest.fixture
def app_logger_payload() -> Dict[str, JsonValue]:
    """The `app` logger of `logging_config_payload`."""
    return {"level": "info", "handlers": ["file"], "propagate": False}


@pytest.fixture
def root_logger_payload() -> Dict[str, JsonValue]:
    """The root logger of `logging_config_payload`."""
    return {"level": "DEBUG", "handlers": ["console"]}


@pytest.fixture
def logging_config_payload(
    plain_formatter_payload: Dict[str, JsonValue],
    console_handler_payload: Dict[str, JsonValue],
    file_handler_payload: Dict[str, JsonValue],
    app_logger_payload: Dict[str, JsonValue],
    root_logger_payload: Dict[str, JsonValue],
) -> Dict[str, JsonValue]:
    """A minimal valid logging configuration, written with `dictConfig` key names.

    It references the section fixtures: mutating a section fixture mutates this configuration.
    """
    return {
        "version": 1,
        "formatters": {"plain": plain_formatter_payload},
        "handlers": {"console": console_handler_payload, "file": file_handler_payload},
        "loggers": {"app": app_logger_payload},
        "root": root_logger_payload,
    }


@pytest.fixture
def isolated_logging() -> Iterator[None]:
    """Snapshot the global logging state and restore it once the test reconfigured logging."""
    root = logging.getLogger()
    root_state = (root.level, root.handlers[:])
    loggers = {
        name: (logger.level, logger.handlers[:], logger.propagate, logger.disabled)
        for name, logger in logging.Logger.manager.loggerDict.items()
        if isinstance(logger, logging.Logger)
    }

    yield

    for handler in root.handlers:
        if handler not in root_state[1]:
            handler.close()
    root.setLevel(root_state[0])
    root.handlers[:] = root_state[1]
    for name, (level, handlers, propagate, disabled) in loggers.items():
        logger = logging.getLogger(name)
        logger.setLevel(level)
        logger.handlers[:] = handlers
        logger.propagate = propagate
        logger.disabled = disabled


@pytest.fixture
def make_marketplace() -> Callable[[CloudProvider, List[MarketplaceSoftware]], CloudMarketplace]:
    """Build a marketplace of the given software."""

    def build(provider: CloudProvider, software: List[MarketplaceSoftware]) -> CloudMarketplace:
        return CloudMarketplace(provider=provider, crawled_at=CRAWLED_AT, software=software)

    return build


def build_software(
    name: str,
    labels: List[str],
    categories: List[SoftwareCategory],
    delivery: DeliveryMethod = DeliveryMethod.SAAS,
    publisher: str = "ACME",
) -> MarketplaceSoftware:
    """Build a marketplace software."""
    return MarketplaceSoftware(
        name=name,
        description=f"{name} description",
        publisher=publisher,
        url=f"https://marketplace.example.com/{name.casefold().replace(' ', '-')}",
        delivery=delivery,
        marketplace_categories=labels,
        categories=categories,
    )


@pytest.fixture
def make_software() -> Callable[..., MarketplaceSoftware]:
    """Build a marketplace software: name, marketplace labels, audiences, then optionally the delivery and publisher."""
    return build_software


def build_report(
    label: str,
    top_shares: List[Tuple[MarketPlayer, float]],
    region: MarketRegion = MarketRegion.WORLDWIDE,
    segment: MarketSegment = MarketSegment.CLOUD_INFRASTRUCTURE,
    **fields: JsonValue,
) -> MarketReport:
    """Build a market report with top-level shares, the other fields given as JSON values."""
    values: Dict[str, JsonValue] = {
        "period": label,
        "region": region.value,
        "segment": segment.value,
        "shares": [{"player": player.value, "share_pct": pct} for player, pct in top_shares],
        "source_url": f"https://www.srgresearch.com/articles/{label.casefold()}",
        "title": f"Cloud market {label}",
        "published": "2026-07-30",
    }
    values.update(fields)
    return MarketReport.model_validate(values)


@pytest.fixture
def make_report() -> Callable[..., MarketReport]:
    """Build a market report: period, (player, share) pairs, then optionally the region, segment and other fields."""
    return build_report


@pytest.fixture
def make_catalogue() -> Callable[[CloudProvider, List[str]], CloudCatalogue]:
    """Build a catalogue of products named after the given names."""

    def build(provider: CloudProvider, names: List[str]) -> CloudCatalogue:
        products = [CloudProduct(name=name, description=f"{name} description") for name in names]
        return CloudCatalogue(provider=provider, crawled_at=CRAWLED_AT, products=products)

    return build


async def run_on_server(url: str, statement: str) -> None:
    """Run a statement on the maintenance database of the test server (creating or dropping a database)."""
    server = make_url(url).set(drivername="postgresql", database="postgres")
    connection = await asyncpg.connect(server.render_as_string(hide_password=False))
    try:
        await connection.execute(statement)
    finally:
        await connection.close()


@pytest.fixture(scope="session")
def database_url() -> Iterator[str]:
    """Create a throw-away database migrated to the head revision, one per test worker, dropped at the end."""
    base = os.getenv(TEST_DATABASE_VARIABLE, "").strip()
    if not base:
        pytest.skip(f"Database test: set {TEST_DATABASE_VARIABLE} (see `uv run install-stack --test`).")
    name = f"poc_crawler_test_{uuid.uuid4().hex[:12]}"
    # From template0, which no session uses: concurrent test runs never wait for each other.
    asyncio.run(run_on_server(base, f'CREATE DATABASE "{name}" TEMPLATE template0'))
    url = make_url(base).set(database=name).render_as_string(hide_password=False)
    try:
        DatabaseMigrator(StorageSettings(url=url)).upgrade()
        yield url
    finally:
        asyncio.run(run_on_server(base, f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))


@pytest.fixture
def storage_settings(database_url: str) -> StorageSettings:
    """The settings of the test database, with small batches so that the tests write several of them."""
    return StorageSettings(url=database_url, pool_size=2, max_overflow=8, batch_size=3)


@pytest.fixture
async def storage(storage_settings: StorageSettings) -> AsyncIterator[Storage]:
    """An open storage on an empty test database."""
    async with Storage(storage_settings) as opened:
        async with opened.database.connect() as connection:
            await connection.execute(text(f"TRUNCATE {STORAGE_TABLES} RESTART IDENTITY CASCADE"))
            await connection.commit()
        yield opened


@pytest.fixture
def gui_loop(storage: Storage, storage_settings: StorageSettings) -> Iterator[StorageLoop]:
    """The storage thread of the GUI, on the emptied test database (seeded through `storage`)."""
    loop = StorageLoop(Storage(storage_settings))
    yield loop
    loop.stop()


def build_product(name: str, deleted: bool = False, caveat: bool = False) -> CloudProduct:
    """Build a product added a week before the crawl, optionally deleted or with an approximate date."""
    return CloudProduct(
        name=name,
        description=f"{name} description",
        url=f"https://cloud.example/{name.casefold().replace(' ', '-')}",
        added_at=CRAWLED_AT - timedelta(days=7),
        added_from=DateSource.WEBSITE,
        added_caveat=DateCaveat.YEAR_ONLY if caveat else None,
        deleted_at=CRAWLED_AT if deleted else None,
    )


async def seed_catalogue(storage: Storage, provider: CloudProvider, products: List[CloudProduct]) -> None:
    """Store a catalogue as it is, with the dates of its products."""
    await storage.catalogues.import_items(provider, CRAWLED_AT, products)


async def seed_marketplace(storage: Storage, provider: CloudProvider, software: List[MarketplaceSoftware]) -> None:
    """Store a marketplace as it is, with the dates of its software."""
    await storage.marketplaces.import_items(provider, CRAWLED_AT, software)


def fill_table[T: DatedItem, R: IdentifiedRow](table: PagedTableModel[T, R], rows: List[R]) -> None:
    """Show rows in a paged table without the storage: they are put in its cache, as read."""
    table._resize(len(rows))
    for start in range(0, max(len(rows), 1), table.PAGE_SIZE):
        table.cache.store(start // table.PAGE_SIZE, rows[start : start + table.PAGE_SIZE])


@pytest.fixture
def offline_loop() -> Iterator[StorageLoop]:
    """A storage thread of the GUI which is never started: the tables are filled by `fill_table`."""
    loop = StorageLoop(Storage(StorageSettings()))
    yield loop
    loop.stop()


# Service compounding: a small panel of three providers and four categories.
COMPOUNDING_CATEGORIES = ["virtual-machines", "kubernetes", "object-storage", "data-lake"]


def compounding_product(provider: CloudProvider, year: int, *categories: str, held: bool = False) -> DatedProduct:
    return DatedProduct(provider=provider, year=year, held=held, categories=list(categories))


@pytest.fixture
def compounding_config() -> CompoundingConfig:
    return CompoundingConfig.model_validate(
        {
            "providers": [
                {"provider": CloudProvider.AWS.value, "start": "2010", "source": "https://example.com/aws"},
                {"provider": CloudProvider.AZURE.value},
                {"provider": CloudProvider.GCP.value},
            ],
            "excluded": [{"provider": CloudProvider.CTYUN.value, "reason": "A telecom operator, fitted apart."}],
            "domains": ["compute", "containers-kubernetes", "storage-services", "data-analytics"],
            "foundations": [
                {
                    "category": "kubernetes",
                    "links": [{"foundation": "virtual-machines", "source": "https://example.com/k"}],
                },
                {
                    "category": "data-lake",
                    "links": [{"foundation": "object-storage", "source": "https://example.com/d"}],
                },
            ],
            "settings": {
                "last_year": 2016,
                "lags": [1, 2],
                "bootstrap": 0,
                "placebo": 0,
                "seed": 1,
                "min_events": 1,
                "held_caveats": ["feed-start"],
                "precedence_share": 0.6,
                "precedence_providers": 1,
                "data_driven_size": 2,
            },
        }
    )


@pytest.fixture
def compounding_data() -> CompoundingData:
    products: List[DatedProduct] = [
        compounding_product(CloudProvider.AWS, 2008, "virtual-machines"),
        compounding_product(CloudProvider.AWS, 2011, "object-storage"),
        compounding_product(CloudProvider.AWS, 2013, "kubernetes"),
        compounding_product(CloudProvider.AWS, 2014, "data-lake"),
        compounding_product(CloudProvider.AZURE, 2011, "virtual-machines"),
        compounding_product(CloudProvider.AZURE, 2013, "object-storage", held=True),
        compounding_product(CloudProvider.AZURE, 2015, "kubernetes"),
        compounding_product(CloudProvider.GCP, 2011, "object-storage"),
        compounding_product(CloudProvider.GCP, 2012, "kubernetes"),
        compounding_product(CloudProvider.GCP, 2013, "virtual-machines"),
    ]
    market = [
        YearValue(year=year, value=10.0 * 1.3 ** (year - 2009), origin=ValueOrigin.CRAWLED)
        for year in range(2009, 2017)
    ]
    shares = [YearValue(provider=CloudProvider.AWS, year=2012, value=30.0, origin=ValueOrigin.CRAWLED)]
    snapshot: Dict[CloudProvider, List[str]] = {
        CloudProvider.AWS: list(COMPOUNDING_CATEGORIES),
        CloudProvider.AZURE: ["virtual-machines", "kubernetes", "object-storage"],
        CloudProvider.GCP: ["virtual-machines", "kubernetes", "object-storage"],
        CloudProvider.OVH: ["virtual-machines", "object-storage"],
    }
    return CompoundingData(
        products=products, shares=shares, market=market, snapshot=snapshot, categories=list(COMPOUNDING_CATEGORIES)
    )


# The builders shared by the FinOps tests: a priced offer, a usage item, and the lever settings.
def lever_offer(label: str, usd: float, provider: str = "amazon-web-services", **fields: RawValue) -> OfferCandidate:
    values = {"label": label, "provider": provider, "region": "eu-west-3", "sku_key": f"{label}-{usd}"}
    return OfferCandidate.model_validate({**values, "service": "EC2", "offer": "m7i.large", "usd": usd, **fields})


def lever_item(label: str, flags: UsageAssumptions, **fields: RawValue) -> UsageItem:
    values = {"label": label, "concept": "Virtual machines", "unit": "hour", "quantity": Decimal(730)}
    return UsageItem.model_validate({**values, "usage": ItemUsage(driver="fixed", assumptions=flags), **fields})


def lever_settings() -> AssumptionSet:
    rule = SustainedUseRule(provider=CloudProvider.GCP, pattern=r"\bN1\b", rates=[1, 0.8, 0.6, 0.4])
    discount = ProviderDiscount(provider=CloudProvider.AWS, percent=10, enabled=True)
    return AssumptionSet(sustained_use=[rule], discounts=[discount])


def errors_of(error: ValidationError) -> List[str]:
    return [type(item["ctx"]["error"]).__name__ for item in error.errors() if "ctx" in item]


# The usage profile of the assumptions dialog tests, and the shipped assumption set they edit.
ASSUMPTIONS_PROFILE = UsageProfile.model_validate(
    {
        "name": "Web",
        "segment": "startup",
        "items": [
            {"label": "Servers", "unit": "hour", "quantity": 1460},
            {"label": "API", "unit": "request", "quantity": 0, "usage": {"driver": "users"}},
        ],
    }
)


@pytest.fixture(scope="module")
def shipped_assumptions() -> AssumptionSet:
    return PricingFileLoader().load(AssumptionSet, USAGE_ASSUMPTIONS_PATH)
