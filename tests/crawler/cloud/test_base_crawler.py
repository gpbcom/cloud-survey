from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from decimal import Decimal
from typing import Awaitable, Callable, ClassVar, Dict, Iterator, List, Optional, Tuple, Union
from unittest.mock import MagicMock, patch

import pytest
from pydantic import JsonValue
from scrapling.spiders import Request, Response, Spider
from scrapling.spiders.session import SessionManager

from crawler.cloud.base import BaseCloudCrawler
from crawler.exception import CatalogueFormatError, EmptyCatalogueError, ParseNotImplementedError
from models.cloud.enums import CloudProvider, PriceModel, PriceTerm, PriceUnit
from models.cloud.products.product import CloudProduct

CrawlPage = Callable[[BaseCloudCrawler, Response], Awaitable[List[Union[Dict[str, JsonValue], Request]]]]


class DummyCrawler(BaseCloudCrawler):
    """Concrete crawler relying on every default of the base class."""


class ListCrawler(BaseCloudCrawler):
    """Crawler extracting the `name|description` lines of a plain text page."""

    name = "list-crawler"
    catalogue_url: ClassVar[str] = "https://catalogue.example.com/products/"

    def extract_products(self, response: Response) -> Iterator[CloudProduct]:
        for line in response.body.decode().splitlines():
            name, _, description = line.partition("|")
            if product := self._build_product(name, description):
                yield product


def page(content: str, url: str = "https://catalogue.example.com/products/") -> Response:
    return Response(url=url, content=content, status=200, reason="OK", cookies={}, headers={}, request_headers={})


def next_data_page(script: str) -> Response:
    return page(f'<html><body><script id="__NEXT_DATA__" type="application/json">{script}</script></body></html>')


class TestConfiguration:
    def test_is_a_spider(self) -> None:
        assert issubclass(BaseCloudCrawler, Spider)

    def test_defaults(self) -> None:
        crawler = DummyCrawler()

        assert crawler.name == "default-crawler"
        assert DummyCrawler.catalogue_url == ""
        assert crawler.allowed_domains == set()
        assert crawler.seen_products == set()

    def test_polite_crawl(self) -> None:
        assert BaseCloudCrawler.robots_txt_obey is True
        assert BaseCloudCrawler.concurrent_requests == 1
        assert BaseCloudCrawler.download_delay == 1.0

    def test_allowed_domain_is_the_catalogue_domain(self) -> None:
        assert ListCrawler().allowed_domains == {"catalogue.example.com"}

    def test_repr_contains_crawler_name(self) -> None:
        assert repr(ListCrawler()) == "<ListCrawler 'list-crawler'>"


class TestSessions:
    def test_registers_a_single_stealth_session(self) -> None:
        crawler = ListCrawler()

        assert crawler._session_manager.session_ids == ["list-crawler-session"]
        assert crawler._session_manager.default_session_id == "list-crawler-session"

    def test_stealth_session_options(self, stealth_session_cls: MagicMock) -> None:
        crawler = DummyCrawler()
        stealth_session_cls.reset_mock()
        manager = MagicMock(spec=SessionManager)

        crawler.configure_sessions(manager)

        stealth_session_cls.assert_called_once_with(
            timeout=120000,
            wait=2000,
            headless=False,
            load_dom=True,
            solve_cloudflare=False,
            retries=3,
            retry_delay=1.0,
        )
        manager.add.assert_called_once_with("default-crawler-session", stealth_session_cls.return_value, lazy=False)

    def test_cloudflare_solver_is_opt_in(self, stealth_session_cls: MagicMock) -> None:
        class ChallengedCrawler(BaseCloudCrawler):
            solve_cloudflare: ClassVar[bool] = True

        crawler = ChallengedCrawler()
        stealth_session_cls.reset_mock()

        crawler.configure_sessions(MagicMock(spec=SessionManager))

        assert stealth_session_cls.call_args.kwargs["solve_cloudflare"] is True

    def test_with_real_stealth_session(self) -> None:
        from scrapling.fetchers import AsyncStealthySession

        with patch("crawler.cloud.base.AsyncStealthySession", AsyncStealthySession):
            crawler = DummyCrawler()

        assert isinstance(crawler._session_manager.get("default-crawler-session"), AsyncStealthySession)


class TestStartRequests:
    async def test_starts_from_the_catalogue_url(self) -> None:
        requests = [request async for request in ListCrawler().start_requests()]

        assert [request.url for request in requests] == ["https://catalogue.example.com/products/"]
        assert requests[0].callback is None  # The engine then calls `parse`.


class TestParse:
    async def test_streams_products_as_dictionaries(self, crawl_page: CrawlPage) -> None:
        results = await crawl_page(ListCrawler(), page("Compute|Virtual machines\nStorage|Object storage"))

        assert results == [
            {"name": "Compute", "description": "Virtual machines", "pricing_policy": [], "url": None},
            {"name": "Storage", "description": "Object storage", "pricing_policy": [], "url": None},
        ]

    async def test_drops_duplicates_case_insensitively(self, crawl_page: CrawlPage) -> None:
        crawler = ListCrawler()

        first = await crawl_page(crawler, page("Compute|Virtual machines\nCOMPUTE|Again"))
        second = await crawl_page(crawler, page("compute|Once more\nStorage|Object storage"))

        assert [item["name"] for item in first + second if isinstance(item, dict)] == ["Compute", "Storage"]
        assert crawler.seen_products == {"compute", "storage"}

    async def test_skips_invalid_entries(self, crawl_page: CrawlPage) -> None:
        results = await crawl_page(ListCrawler(), page("Compute|\n|Nameless\nStorage|Object storage"))

        assert [item["name"] for item in results if isinstance(item, dict)] == ["Storage"]

    async def test_raises_when_the_page_has_no_product(
        self, crawl_page: CrawlPage, caplog: pytest.LogCaptureFixture
    ) -> None:
        with pytest.raises(EmptyCatalogueError) as exc_info:
            await crawl_page(ListCrawler(), page("Compute|\nnot a product"))

        assert (exc_info.value.crawler, exc_info.value.url) == (
            "list-crawler",
            "https://catalogue.example.com/products/",
        )
        assert "The list-crawler catalogue page https://catalogue.example.com/products/ holds no product." in [
            record.getMessage() for record in caplog.records if record.levelname == "ERROR"
        ]

    async def test_does_not_raise_when_every_product_was_already_streamed(self, crawl_page: CrawlPage) -> None:
        crawler = ListCrawler()
        await crawl_page(crawler, page("Compute|Virtual machines"))

        assert await crawl_page(crawler, page("Compute|Virtual machines")) == []

    async def test_extraction_must_be_implemented(
        self, crawl_page: CrawlPage, caplog: pytest.LogCaptureFixture
    ) -> None:
        with pytest.raises(ParseNotImplementedError) as exc_info:
            await crawl_page(DummyCrawler(), page("Compute|Virtual machines"))

        assert exc_info.value.crawler == "DummyCrawler"
        assert "The DummyCrawler crawler does not implement the catalogue extraction." in [
            record.getMessage() for record in caplog.records if record.levelname == "ERROR"
        ]


class TestOnStart:
    async def test_new_crawl_forgets_previous_products(self) -> None:
        crawler = ListCrawler()
        crawler.seen_products.add("compute")

        await crawler.on_start()

        assert crawler.seen_products == set()

    async def test_resumed_crawl_keeps_previous_products(self) -> None:
        crawler = ListCrawler()
        crawler.seen_products.add("compute")

        await crawler.on_start(resuming=True)

        assert crawler.seen_products == {"compute"}


class TestBuildProduct:
    def test_collapses_whitespaces(self) -> None:
        product = DummyCrawler()._build_product("  Kubernetes\n Kapsule ", "Managed\u00a0Kubernetes\t ")

        assert product == CloudProduct(name="Kubernetes Kapsule", description="Managed Kubernetes")

    def test_keeps_the_catalogue_categories_cleaned(self) -> None:
        product = DummyCrawler()._build_product(
            "Run", "Containers", categories=["  Serverless\n computing ", None, "", "Containers", "Containers"]
        )

        assert product is not None
        assert product.catalogue_categories == ["Serverless computing", "Containers"]
        assert product.item_dump()["catalogue_categories"] == ["Serverless computing", "Containers"]

    def test_without_categories_none_is_streamed(self) -> None:
        product = DummyCrawler()._build_product("Run", "Containers")

        assert product is not None
        assert product.catalogue_categories == []
        assert "catalogue_categories" not in product.item_dump()

    @pytest.mark.parametrize(
        ("name", "description"), [(None, "Description"), ("Name", None), ("  ", "Description"), ("x" * 201, "D")]
    )
    def test_invalid_entries_are_skipped(self, name: Optional[str], description: Optional[str]) -> None:
        assert DummyCrawler()._build_product(name, description) is None

    def test_long_description_is_shortened_at_a_sentence_end(self) -> None:
        sentence = "Observability for every cloud workload. "
        product = DummyCrawler()._build_product("Datadog", sentence * 40)

        assert product is not None
        assert len(product.description) <= BaseCloudCrawler.DESCRIPTION_LIMIT
        assert product.description.endswith("workload.")
        assert len(product.description) > BaseCloudCrawler.DESCRIPTION_LIMIT // 2

    def test_long_description_without_sentence_end_is_cut_at_a_word(self) -> None:
        product = DummyCrawler()._build_product("MongoDB Atlas", "word, " * 300)

        assert product is not None
        assert len(product.description) <= BaseCloudCrawler.DESCRIPTION_LIMIT
        assert product.description.endswith("word\u2026")

    def test_chinese_sentence_ends_are_kept(self) -> None:
        product = DummyCrawler()._build_product("云服务器", "弹性计算服务。" * 200)

        assert product is not None
        assert product.description.endswith("\u3002")
        assert len(product.description) <= BaseCloudCrawler.DESCRIPTION_LIMIT

    def test_short_description_is_unchanged(self) -> None:
        assert DummyCrawler()._shorten("Short.") == "Short."


class TestNextData:
    def test_reads_the_embedded_json(self) -> None:
        data = DummyCrawler()._next_data(next_data_page(json.dumps({"props": {"pageProps": {"a": 1}}})))

        assert data == {"props": {"pageProps": {"a": 1}}}

    @pytest.mark.parametrize(
        ("response", "reason"),
        [
            (page("<html><body>No script</body></html>"), "is missing"),
            (next_data_page("{not json"), "is not JSON"),
            (next_data_page("[1, 2]"), "is not a JSON object"),
        ],
    )
    def test_rejects_unexpected_content(
        self, response: Response, reason: str, caplog: pytest.LogCaptureFixture
    ) -> None:
        with pytest.raises(CatalogueFormatError, match=reason) as exc_info:
            DummyCrawler()._next_data(response)

        assert exc_info.value.url == response.url
        assert [record.levelname for record in caplog.records].count("ERROR") == 1


class TestJsonHelpers:
    @pytest.mark.parametrize(("value", "expected"), [({"a": 1}, {"a": 1}), ([1], {}), ("a", {}), (None, {})])
    def test_as_object(self, value: JsonValue, expected: Dict[str, JsonValue]) -> None:
        assert DummyCrawler()._as_object(value) == expected

    @pytest.mark.parametrize(("value", "expected"), [("a", "a"), ("", ""), (1, None), (None, None), (["a"], None)])
    def test_as_text(self, value: JsonValue, expected: Optional[str]) -> None:
        assert DummyCrawler()._as_text(value) == expected

    def test_walk_objects_depth_first(self) -> None:
        document: JsonValue = {"id": 1, "children": [{"id": 2, "children": [{"id": 3}]}, "text", {"id": 4}]}

        ids = [node["id"] for node in DummyCrawler()._walk_objects(document)]

        assert ids == [1, 2, 3, 4]

    @pytest.mark.parametrize("value", ["text", 1, None, []])
    def test_walk_objects_without_object(self, value: JsonValue) -> None:
        assert list(DummyCrawler()._walk_objects(value)) == []

    @pytest.mark.parametrize(("text", "expected"), [(None, ""), ("", ""), (" a \n b\u00a0c ", "a b c")])
    def test_clean_text(self, text: Optional[str], expected: str) -> None:
        assert DummyCrawler()._clean_text(text) == expected


class TestLogging:
    """The crawler logs go through the application logging configuration."""

    def test_initialization_is_logged_through_the_application_logging(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.DEBUG, logger="scrapling.spiders.list-crawler")

        ListCrawler()

        records = [record for record in caplog.records if "CA bundle" not in record.getMessage()]
        assert [(record.levelname, record.getMessage()) for record in records] == [
            ("DEBUG", "Configuring the stealth browser session list-crawler-session."),
            ("INFO", "Spider initialized"),
            ("DEBUG", "list-crawler uses 0 curated launches."),
            (
                "DEBUG",
                "list-crawler crawler ready: catalogue https://catalogue.example.com/products/, "
                "allowed domains {'catalogue.example.com'}.",
            ),
        ]

    def test_spider_logger_is_routed_to_the_application_logging(self) -> None:
        crawler = ListCrawler()

        assert crawler.logger.name == "scrapling.spiders.list-crawler"
        assert crawler.logger.propagate is True
        assert not [handler for handler in crawler.logger.handlers if type(handler) is logging.StreamHandler]
        assert crawler.logger.handlers  # Scrapling's log counter, used by the crawl stats, is kept.

    async def test_extracted_products_are_logged(self, crawl_page: CrawlPage, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.DEBUG, logger="scrapling.spiders.list-crawler")

        await crawl_page(ListCrawler(), page("Compute|Virtual machines\nCOMPUTE|Again\nStorage|Object storage"))

        records = [(record.levelname, record.getMessage()) for record in caplog.records]
        assert ("INFO", "Product extracted from list-crawler: Compute - Virtual machines") in records
        assert ("INFO", "Product extracted from list-crawler: Storage - Object storage") in records
        assert ("DEBUG", "Skipping the duplicated product 'COMPUTE'.") in records
        assert records[-1] == (
            "INFO",
            "list-crawler catalogue page https://catalogue.example.com/products/ parsed: "
            "2 new products, 1 duplicates skipped.",
        )

    async def test_invalid_entries_are_logged_as_warnings(
        self, crawl_page: CrawlPage, caplog: pytest.LogCaptureFixture
    ) -> None:
        await crawl_page(ListCrawler(), page("Compute|\nStorage|Object storage"))

        warnings = [record.getMessage() for record in caplog.records if record.levelno == logging.WARNING]
        assert warnings == [
            "Skipping the invalid catalogue entry 'Compute' (description: Value error, "
            + ("The name or description field(s) cannot be empty.).")
        ]

    async def test_crawl_start_and_end_are_logged(self, caplog: pytest.LogCaptureFixture) -> None:
        crawler = ListCrawler()
        caplog.clear()  # Drop the initialization logs.

        await crawler.on_start()
        crawler.seen_products.update({"compute", "storage"})
        await crawler.on_start(resuming=True)
        await crawler.on_close()

        assert [record.getMessage() for record in caplog.records if record.levelno == logging.INFO] == [
            "Starting the list-crawler catalogue crawl from https://catalogue.example.com/products/.",
            "Resuming the list-crawler catalogue crawl (2 products already streamed).",
            "The list-crawler catalogue crawl is over: 2 products streamed.",
            "Every list-crawler product has a launch date, known gaps excepted.",
        ]

    async def test_fetch_errors_are_logged(self, caplog: pytest.LogCaptureFixture) -> None:
        request = Request("https://catalogue.example.com/products/")

        await ListCrawler().on_error(request, TimeoutError("browser timeout"))

        assert caplog.records[-1].levelno == logging.ERROR
        assert caplog.records[-1].getMessage() == (
            "Fetching the list-crawler catalogue page https://catalogue.example.com/products/ failed: "
            "TimeoutError('browser timeout')"
        )

    async def test_crawler_errors_are_not_logged_twice(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.DEBUG, logger="scrapling.spiders.list-crawler")
        request = Request("https://catalogue.example.com/products/")
        error = EmptyCatalogueError("list-crawler", request.url)

        await ListCrawler().on_error(request, error)

        assert caplog.records[-1].levelno == logging.DEBUG
        assert not [record for record in caplog.records if record.levelno >= logging.ERROR]


class PrefixedCrawler(BaseCloudCrawler):
    """Crawler of a catalogue with a complementary source and brand prefixes."""

    name = "prefixed-crawler"
    catalogue_url: ClassVar[str] = "https://catalogue.example.com/products/"
    complement_urls: ClassVar[Tuple[str, ...]] = ("https://docs.example.org/",)
    name_prefixes: ClassVar[Tuple[str, ...]] = ("Example ", "Example Cloud ")


class TestSources:
    def test_allowed_domains_cover_every_source(self) -> None:
        assert PrefixedCrawler().allowed_domains == {"catalogue.example.com", "docs.example.org"}

    async def test_main_listing_before_the_complements(self) -> None:
        requests = [request async for request in PrefixedCrawler().start_requests()]

        assert [(request.url, request.priority) for request in requests] == [
            ("https://catalogue.example.com/products/", BaseCloudCrawler.PRIMARY_PRIORITY),
            ("https://docs.example.org/", 0),
        ]


class TestDeduplication:
    @pytest.mark.parametrize(
        ("name", "key"),
        [
            ("Example Cloud Run", "run"),
            ("Example Run", "run"),
            ("  example   RUN ", "run"),
            ("Run (preview)", "run"),
            ("Key Management Service (KMS)", "keymanagementservice"),
            ("Example", "example"),
            ("(Beta)", "(beta)"),
            ("云服务器 BCC", "云服务器bcc"),
            ("人脸识别", "人脸识别"),
            ("云数据库\uff08公测\uff09", "云数据库"),
            ("Example Cloud Café-Storage", "caféstorage"),
        ],
    )
    def test_name_keys(self, name: str, key: str) -> None:
        assert PrefixedCrawler()._name_key(name) == key

    @pytest.mark.parametrize(
        ("url", "key"),
        [
            ("https://www.Example.com/Products/Run/?utm=1#top", "example.com/products/run"),
            ("http://example.com/products/run", "example.com/products/run"),
        ],
    )
    def test_url_keys(self, url: str, key: str) -> None:
        assert PrefixedCrawler()._url_key(url) == key

    def test_same_name_or_same_url_is_a_duplicate(self) -> None:
        crawler = PrefixedCrawler()
        run = CloudProduct(name="Example Run", description="Containers", url="https://example.com/run/")

        assert crawler._is_new(run)
        assert not crawler._is_new(CloudProduct(name="Run", description="Same name"))
        assert not crawler._is_new(
            CloudProduct(name="Serverless containers", description="d", url="https://example.com/run")
        )
        assert crawler._is_new(CloudProduct(name="Functions", description="Another product"))
        assert crawler.seen_urls == {"example.com/run"}

    def test_remembered_former_names(self) -> None:
        crawler = PrefixedCrawler()

        crawler._remember(["Example Kubernetes Engine", "  "])

        assert crawler.seen_products == {"kubernetesengine"}
        assert not crawler._is_new(CloudProduct(name="Kubernetes Engine", description="Former name"))

    def test_stream_logs_and_dumps_new_products(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.DEBUG, logger="scrapling.spiders.prefixed-crawler")
        crawler = PrefixedCrawler()
        product = CloudProduct(name="Run", description="Containers")

        assert crawler._stream(product) == {
            "name": "Run",
            "description": "Containers",
            "pricing_policy": [],
            "url": None,
        }
        assert crawler._stream(product) is None
        assert caplog.messages[-1] == "Skipping the duplicated product 'Run'."

    async def test_new_crawl_forgets_previous_urls(self) -> None:
        crawler = PrefixedCrawler()
        crawler.seen_urls.add("example.com/run")

        await crawler.on_start()

        assert crawler.seen_urls == set()


class TestProductUrl:
    def test_keeps_absolute_links(self) -> None:
        product = DummyCrawler()._build_product("Run", "Containers", " https://example.com/run ")

        assert product is not None
        assert product.url == "https://example.com/run"

    @pytest.mark.parametrize("url", ["/run/", "#", "mailto:team@example.com", "https://"])
    def test_drops_invalid_links_but_keeps_the_product(self, url: str) -> None:
        product = DummyCrawler()._build_product("Run", "Containers", url)

        assert product == CloudProduct(name="Run", description="Containers")


class PageCrawler(BaseCloudCrawler):
    """Crawler whose listing gives product links, the products being read on their pages."""

    name = "page-crawler"
    catalogue_url: ClassVar[str] = "https://catalogue.example.com/products/"

    def _page_title(self, title: str) -> str:
        return super()._page_title(title.removesuffix(" | Example"))


PRODUCT_URL = "https://catalogue.example.com/products/run/"


def product_page(
    head: str, body: str = "", url: str = PRODUCT_URL, meta: Optional[Dict[str, JsonValue]] = None
) -> Response:
    return Response(
        url=url,
        content=f"<html><head>{head}</head><body>{body}</body></html>",
        status=200,
        reason="OK",
        cookies={},
        headers={},
        request_headers={},
        meta={BaseCloudCrawler.PRODUCT_PAGE: PRODUCT_URL} if meta is None else meta,
    )


class TestProductPages:
    def test_request_marks_the_product_page(self) -> None:
        request = PageCrawler()._product_page_request(PRODUCT_URL)

        assert request is not None
        assert (request.url, request.priority, request.meta) == (
            PRODUCT_URL,
            0,
            {BaseCloudCrawler.PRODUCT_PAGE: PRODUCT_URL},
        )

    def test_request_keeps_the_listed_name(self) -> None:
        request = PageCrawler()._product_page_request(PRODUCT_URL, "  Example   Run ")

        assert request is not None
        assert request.meta[BaseCloudCrawler.PRODUCT_NAME] == "Example Run"

    def test_blank_listed_name_is_ignored(self) -> None:
        request = PageCrawler()._product_page_request(PRODUCT_URL, " ")

        assert request is not None
        assert BaseCloudCrawler.PRODUCT_NAME not in request.meta

    def test_page_of_a_streamed_product_is_not_requested(self) -> None:
        crawler = PageCrawler()
        crawler.seen_urls.add(crawler._url_key(PRODUCT_URL))

        assert crawler._product_page_request("https://www.catalogue.example.com/products/run") is None

    async def test_reads_the_open_graph_title_and_the_description(self, crawl_page: CrawlPage) -> None:
        head = '<meta property="og:title" content="Run | Example"><meta name="Description" content="Serverless.">'

        results = await crawl_page(PageCrawler(), product_page(head, "<h1>Heading</h1>"))

        assert results == [{"name": "Run", "description": "Serverless.", "pricing_policy": [], "url": PRODUCT_URL}]

    async def test_falls_back_to_the_heading_and_the_open_graph_description(self, crawl_page: CrawlPage) -> None:
        head = '<meta property="og:description" content="Serverless."><meta name="description" content=" ">'

        results = await crawl_page(PageCrawler(), product_page(head, "<h1> Cloud <b>Run</b> </h1>"))

        assert results == [
            {"name": "Cloud Run", "description": "Serverless.", "pricing_policy": [], "url": PRODUCT_URL}
        ]

    async def test_listed_name_is_preferred(self, crawl_page: CrawlPage) -> None:
        meta: Dict[str, JsonValue] = {BaseCloudCrawler.PRODUCT_PAGE: PRODUCT_URL, BaseCloudCrawler.PRODUCT_NAME: "Run"}
        head = '<meta property="og:title" content="Run: the serverless platform?"><meta name="description" content="X">'

        results = await crawl_page(PageCrawler(), product_page(head, meta=meta))

        assert [result["name"] for result in results if isinstance(result, dict)] == ["Run"]

    @pytest.mark.parametrize(
        "response",
        [
            product_page('<meta property="og:title" content="Run: what is serverless">'),
            product_page('<meta property="og:title" content="What is Run?">'),
            product_page('<meta name="description" content="No title.">'),
            product_page('<meta property="og:title" content="Run">', url="https://catalogue.example.com/products/"),
        ],
        ids=["article", "question", "untitled", "redirected"],
    )
    async def test_non_product_pages_are_skipped(self, crawl_page: CrawlPage, response: Response) -> None:
        assert await crawl_page(PageCrawler(), response) == []

    @pytest.mark.parametrize(
        ("url", "kept"),
        [
            ("https://catalogue.example.com/products/compute/run/", True),
            ("https://catalogue.example.com/", False),
            ("https://other.example.com/products/run/", False),
        ],
        ids=["moved", "home-page", "other-website"],
    )
    async def test_moved_page_of_a_listed_product(self, crawl_page: CrawlPage, url: str, kept: bool) -> None:
        meta: Dict[str, JsonValue] = {BaseCloudCrawler.PRODUCT_PAGE: PRODUCT_URL, BaseCloudCrawler.PRODUCT_NAME: "Run"}
        head = '<meta name="description" content="Serverless.">'

        results = await crawl_page(PageCrawler(), product_page(head, url=url, meta=meta))

        expected = [{"name": "Run", "description": "Serverless.", "pricing_policy": [], "url": url}]
        assert results == (expected if kept else [])

    async def test_missing_page_is_skipped(self, crawl_page: CrawlPage) -> None:
        response = product_page('<meta property="og:title" content="Not found"><meta name="description" content="X">')
        response.status = 404

        assert await crawl_page(PageCrawler(), response) == []

    async def test_page_of_a_streamed_product_is_skipped(self, crawl_page: CrawlPage) -> None:
        crawler = PageCrawler()
        head = '<meta property="og:title" content="Run"><meta name="description" content="Serverless.">'

        first = await crawl_page(crawler, product_page(head))
        second = await crawl_page(crawler, product_page(head))

        assert (len(first), second) == (1, [])

    def test_meta_content_order_and_case(self) -> None:
        response = product_page(
            '<meta name="DESCRIPTION" content="First"><meta name="description" content="Second">'
            '<meta property="og:description" content="Open Graph"><meta content="No name">'
        )

        crawler = PageCrawler()

        assert crawler._meta_content(response, "og:description", "description") == "Open Graph"
        assert crawler._meta_content(response, "description") == "First"
        assert crawler._meta_content(response, "keywords") is None

    def test_request_carries_the_listed_categories(self) -> None:
        categories = ("Compute", "Serverless")

        request = PageCrawler()._product_page_request(PRODUCT_URL, "Run", categories=categories)

        assert request is not None
        assert request.meta[BaseCloudCrawler.PRODUCT_CATEGORIES] == ["Compute", "Serverless"]
        assert isinstance(request.meta[BaseCloudCrawler.PRODUCT_CATEGORIES], list)

    @pytest.mark.parametrize("categories", [None, [], ()], ids=["none", "empty-list", "empty-tuple"])
    def test_request_without_categories_has_no_categories_meta(self, categories: Optional[List[str]]) -> None:
        request = PageCrawler()._product_page_request(PRODUCT_URL, "Run", categories=categories)

        assert request is not None
        assert BaseCloudCrawler.PRODUCT_CATEGORIES not in request.meta

    def test_request_categories_are_a_copy(self) -> None:
        categories = ["Compute"]

        request = PageCrawler()._product_page_request(PRODUCT_URL, categories=categories)
        categories.append("Storage")

        assert request is not None
        assert request.meta[BaseCloudCrawler.PRODUCT_CATEGORIES] == ["Compute"]

    async def test_page_product_is_filed_under_the_request_categories(self, crawl_page: CrawlPage) -> None:
        meta: Dict[str, JsonValue] = {
            BaseCloudCrawler.PRODUCT_PAGE: PRODUCT_URL,
            BaseCloudCrawler.PRODUCT_CATEGORIES: [" Compute ", "", "Serverless  Apps", "Compute"],
        }
        head = '<meta property="og:title" content="Run | Example"><meta name="description" content="Serverless.">'

        results = await crawl_page(PageCrawler(), product_page(head, meta=meta))

        assert results == [
            {
                "name": "Run",
                "description": "Serverless.",
                "pricing_policy": [],
                "url": PRODUCT_URL,
                "catalogue_categories": ["Compute", "Serverless Apps"],
            }
        ]

    @pytest.mark.parametrize("categories", [None, "Compute", []], ids=["missing", "not-a-list", "empty"])
    def test_page_product_without_request_categories(self, categories: JsonValue) -> None:
        meta: Dict[str, JsonValue] = {BaseCloudCrawler.PRODUCT_PAGE: PRODUCT_URL}
        if categories is not None:
            meta[BaseCloudCrawler.PRODUCT_CATEGORIES] = categories
        head = '<meta property="og:title" content="Run"><meta name="description" content="Serverless.">'

        product = PageCrawler()._page_product(product_page(head, meta=meta))

        assert product is not None
        assert product.catalogue_categories == []

    async def test_requested_categories_reach_the_page_product(self, crawl_page: CrawlPage) -> None:
        crawler = PageCrawler()
        request = crawler._product_page_request(PRODUCT_URL, "Run", categories=["Compute"])
        assert request is not None
        head = '<meta name="description" content="Serverless.">'

        results = await crawl_page(crawler, product_page(head, meta=request.meta))

        assert [result["catalogue_categories"] for result in results if isinstance(result, dict)] == [["Compute"]]


def listed(name: str, url: Optional[str], *categories: str) -> CloudProduct:
    return CloudProduct(name=name, description=f"{name} description.", url=url, catalogue_categories=list(categories))


class TestMergeCategories:
    def test_occurrences_of_the_same_name_are_merged(self) -> None:
        products = [
            listed("Run", "https://catalogue.example.com/run", "Compute"),
            listed("run", "https://catalogue.example.com/other-run", "Serverless"),
        ]

        merged = PrefixedCrawler()._merge_categories(products)

        assert [(product.name, product.url, product.catalogue_categories) for product in merged] == [
            ("Run", "https://catalogue.example.com/run", ["Compute", "Serverless"])
        ]

    def test_occurrences_of_the_same_url_are_merged(self) -> None:
        products = [
            listed("Run", "https://catalogue.example.com/run/", "Compute"),
            listed("Cloud Run", "https://www.catalogue.example.com/run?ref=menu", "Containers"),
        ]

        merged = PageCrawler()._merge_categories(products)

        assert [(product.name, product.catalogue_categories) for product in merged] == [
            ("Run", ["Compute", "Containers"])
        ]

    def test_brand_prefix_is_ignored_when_matching_names(self) -> None:
        products = [listed("Example Run", None, "Compute"), listed("Run", None, "Serverless")]

        merged = PrefixedCrawler()._merge_categories(products)

        assert [(product.name, product.catalogue_categories) for product in merged] == [
            ("Example Run", ["Compute", "Serverless"])
        ]

    def test_first_occurrence_order_is_kept(self) -> None:
        products = [
            listed("Run", None, "Serverless"),
            listed("Store", None, "Storage"),
            listed("Run", None, "Compute", "Serverless"),
            listed("Queue", None),
            listed("Store", None, "Backup"),
        ]

        merged = PageCrawler()._merge_categories(products)

        assert [(product.name, product.catalogue_categories) for product in merged] == [
            ("Run", ["Serverless", "Compute"]),
            ("Store", ["Storage", "Backup"]),
            ("Queue", []),
        ]

    def test_distinct_products_are_kept_unchanged(self) -> None:
        products = [listed("Run", "https://catalogue.example.com/run", "Compute"), listed("Store", None)]

        merged = PageCrawler()._merge_categories(iter(products))

        assert merged == products

    def test_merged_product_is_validated(self) -> None:
        first = listed("Run", None, "Compute")
        again = CloudProduct.model_construct(
            name="Run", description="Run.", url=None, catalogue_categories=["  Serverless   Apps ", " ", "Compute"]
        )

        merged = PageCrawler()._merge_categories([first, again])

        assert merged[0].catalogue_categories == ["Compute", "Serverless Apps"]
        assert merged[0] is not first
        assert first.catalogue_categories == ["Compute"]

    def test_merged_product_keeps_its_other_fields(self) -> None:
        added = datetime(2024, 1, 2, tzinfo=UTC)
        first = CloudProduct(
            name="Run", description="Serverless.", url=PRODUCT_URL, added_at=added, catalogue_categories=["A"]
        )

        merged = PageCrawler()._merge_categories([first, listed("Run", None, "B")])

        assert merged[0].model_dump() == {**first.model_dump(), "catalogue_categories": ["A", "B"]}

    def test_invalid_merged_product_keeps_the_first_occurrence(self, caplog: pytest.LogCaptureFixture) -> None:
        first = CloudProduct.model_construct(name="Run", description="", url=None, catalogue_categories=["A"])

        with caplog.at_level(logging.WARNING):
            merged = PageCrawler()._merge_categories([first, listed("Run", None, "B")])

        assert merged == [first]
        assert "Keeping the categories of the first 'Run' listing" in caplog.text


class TestSitemap:
    def test_lists_the_pages_once(self) -> None:
        sitemap = (
            "<urlset><url><loc> https://example.com/a?x=1&amp;y=2 </loc></url>"
            "<url><loc><![CDATA[https://example.com/b]]></loc></url><url><loc>https://example.com/b</loc></url></urlset>"
        )

        assert PageCrawler()._sitemap_urls(page(sitemap, "https://example.com/sitemap.xml")) == [
            "https://example.com/a?x=1&y=2",
            "https://example.com/b",
        ]

    def test_empty_sitemap_is_an_error(self, caplog: pytest.LogCaptureFixture) -> None:
        with pytest.raises(CatalogueFormatError, match="lists no page"):
            PageCrawler()._sitemap_urls(page("<urlset></urlset>", "https://example.com/sitemap.xml"))

        assert any(record.levelname == "ERROR" for record in caplog.records)


class TestJsonBody:
    def test_reads_the_raw_body(self) -> None:
        assert PageCrawler()._json_body(page('{"products": [1]}')) == {"products": [1]}

    def test_rejects_a_page_which_is_not_json(self, caplog: pytest.LogCaptureFixture) -> None:
        with pytest.raises(CatalogueFormatError, match="is not JSON"):
            PageCrawler()._json_body(page("<html>Blocked</html>"))

        assert any(record.levelname == "ERROR" for record in caplog.records)


class TestWebsiteDates:
    def test_parse_date(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.DEBUG)
        crawler = PageCrawler()

        assert crawler._parse_date("2026-07-31T13:50:20.900074515-04:00") == datetime(
            2026, 7, 31, 17, 50, 20, 900074, tzinfo=UTC
        )
        assert crawler._parse_date(1792120332000) == datetime(2026, 10, 16, 3, 12, 12, tzinfo=UTC)
        assert crawler._parse_date("last week", "Run") is None
        assert "Ignoring the unreadable date 'last week' of the entry 'Run'." in caplog.messages

    def test_sitemap_entries_keep_the_last_modification(self) -> None:
        sitemap = (
            "<urlset><url><loc>https://example.com/a</loc><lastmod>2025-12-04T15:08:01+01:00</lastmod></url>"
            "<url><loc>https://example.com/b</loc></url>"
            "<url><loc>https://example.com/a</loc><lastmod>2020-01-01</lastmod></url></urlset>"
        )
        index = "<sitemapindex><sitemap><loc>https://example.com/s1.xml</loc><lastmod>2026-01-01</lastmod></sitemap>"

        crawler = PageCrawler()

        assert crawler._sitemap_entries(page(sitemap, "https://example.com/sitemap.xml")) == {
            "https://example.com/a": "2025-12-04T15:08:01+01:00",
            "https://example.com/b": None,
        }
        assert crawler._sitemap_entries(page(index, "https://example.com/sitemap.xml")) == {
            "https://example.com/s1.xml": "2026-01-01"
        }

    def test_request_carries_the_sitemap_date(self) -> None:
        request = PageCrawler()._product_page_request(PRODUCT_URL, updated="2025-12-04")

        assert request is not None
        assert request.meta[BaseCloudCrawler.PRODUCT_UPDATED] == "2025-12-04"

    async def test_page_dates(self, crawl_page: CrawlPage) -> None:
        head = (
            '<meta property="og:title" content="Run"><meta name="description" content="Serverless.">'
            '<meta property="article:published_time" content="2024-03-01T10:00:00Z">'
            '<meta name="cpp-last-modified-time" content="2022-12-13 21:03:56Z">'
        )

        results = await crawl_page(PageCrawler(), product_page(head))

        assert results == [
            {
                "name": "Run",
                "description": "Serverless.",
                "pricing_policy": [],
                "url": PRODUCT_URL,
                "added_at": "2024-03-01T10:00:00Z",
                "added_caveat": "page-published",
                "updated_at": "2022-12-13T21:03:56Z",
                "updated_caveat": "page-modified",
            }
        ]

    async def test_sitemap_date_is_preferred_to_the_page_one(self, crawl_page: CrawlPage) -> None:
        meta: Dict[str, JsonValue] = {
            BaseCloudCrawler.PRODUCT_PAGE: PRODUCT_URL,
            BaseCloudCrawler.PRODUCT_UPDATED: "2025-12-04T15:08:01+01:00",
        }
        head = (
            '<meta property="og:title" content="Run"><meta name="description" content="Serverless.">'
            '<meta property="article:modified_time" content="2020-01-01">'
        )

        results = await crawl_page(PageCrawler(), product_page(head, meta=meta))

        assert [result.get("updated_at") for result in results if isinstance(result, dict)] == ["2025-12-04T14:08:01Z"]


SITEMAP_URL = "https://catalogue.example.com/sitemap.xml"


class DatedCrawler(ListCrawler):
    """Crawler whose listing products are dated by the sitemap of their pages."""

    name = "dated-crawler"
    complement_urls: ClassVar[Tuple[str, ...]] = (SITEMAP_URL, "https://catalogue.example.com/more/")
    dates_sitemaps: ClassVar[Tuple[str, ...]] = (SITEMAP_URL,)

    def extract_products(self, response: Response) -> Iterator[CloudProduct]:
        for line in response.body.decode().splitlines():
            name, _, url = line.partition("|")
            if product := self._build_product(name, f"{name} service", url or None):
                yield product


def sitemap_page(entries: List[Tuple[str, str]], status: int = 200) -> Response:
    urls = "".join(f"<url><loc>{url}</loc><lastmod>{lastmod}</lastmod></url>" for url, lastmod in entries)
    return Response(
        url=SITEMAP_URL,
        content=f"<urlset>{urls}</urlset>",
        status=status,
        reason="OK",
        cookies={},
        headers={},
        request_headers={},
        meta={BaseCloudCrawler.PAGE_DATES: SITEMAP_URL},
    )


class TestSitemapDates:
    async def test_the_sitemaps_are_read_first_and_requested_again(self) -> None:
        requests = [request async for request in DatedCrawler().start_requests()]

        assert [(request.url, request.priority, request.dont_filter) for request in requests] == [
            (SITEMAP_URL, BaseCloudCrawler.DATES_PRIORITY, True),
            ("https://catalogue.example.com/products/", BaseCloudCrawler.PRIMARY_PRIORITY, False),
            (SITEMAP_URL, 0, True),
            ("https://catalogue.example.com/more/", 0, False),
        ]
        assert requests[0].meta == {BaseCloudCrawler.PAGE_DATES: SITEMAP_URL}

    async def test_listing_products_are_dated_by_their_page(self, crawl_page: CrawlPage) -> None:
        crawler = DatedCrawler()
        dated = [("https://www.catalogue.example.com/run/", "2025-12-04T15:08:01+01:00"), (PRODUCT_URL, "2024-01-02")]

        assert await crawl_page(crawler, sitemap_page(dated)) == []
        results = await crawl_page(
            crawler, page("Run|https://catalogue.example.com/run\nBatch|\nJobs|https://x.example/")
        )

        assert [
            (result.get("updated_at"), result.get("updated_caveat")) for result in results if isinstance(result, dict)
        ] == [
            ("2025-12-04T14:08:01Z", "page-modified"),
            (None, None),
            (None, None),
        ]

    async def test_sitemap_of_one_day_is_ignored(self, crawl_page: CrawlPage, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.INFO)
        crawler = DatedCrawler()
        entries = [(f"https://catalogue.example.com/p{index}/", "2026-10-16") for index in range(10)]

        await crawl_page(crawler, sitemap_page(entries))

        assert crawler.page_dates == {}
        assert any("dates its 10 pages 2026-10-16, its generation date" in message for message in caplog.messages)

    async def test_missing_sitemap(self, crawl_page: CrawlPage, caplog: pytest.LogCaptureFixture) -> None:
        crawler = DatedCrawler()

        assert await crawl_page(crawler, sitemap_page([], status=404)) == []
        assert "The dated-crawler sitemap https://catalogue.example.com/sitemap.xml is unavailable (HTTP 404)." in (
            caplog.messages
        )

    async def test_new_crawl_forgets_the_page_dates(self) -> None:
        crawler = DatedCrawler()
        crawler.page_dates["catalogue.example.com/run"] = "2024-01-02"

        await crawler.on_start()

        assert crawler.page_dates == {}


@pytest.mark.parametrize("value", ["0004-01-01T00:00:00Z", "1989-12-31", "2999-01-01"])
def test_implausible_dates_are_dropped(value: str, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)

    assert PageCrawler()._parse_date(value, "Run") is None
    assert any("Ignoring the implausible date" in message for message in caplog.messages)


@pytest.mark.parametrize(
    ("text", "amount", "currency"),
    [
        ("€ 1,234.50 + VAT / month", "1234.50", "EUR"),
        ("1 297,50 ₽", "1297.50", "RUB"),
        ("19.99 € + VAT", "19.99", "EUR"),
        ("US$0.012/hour", "0.012", "USD"),
        ("1.250.000 \u0440\u0443\u0431.", "1250000", "RUB"),
        ("£5", "5", "GBP"),
    ],
)
def test_an_amount_of_money_is_read_whatever_its_writing(text: str, amount: str, currency: str) -> None:
    assert DummyCrawler()._money(text) == (Decimal(amount), currency)


def test_the_unit_of_a_page_price_comes_from_the_closest_text() -> None:
    crawler = DummyCrawler()

    assert crawler._page_unit("€ 9.00", "Monthly price", "Small")[0] == PriceUnit.MONTH
    assert crawler._page_unit("0.02 € per GB / month")[0] == PriceUnit.GIB_MONTH
    assert crawler._page_unit("€0,10 / 1GB everywhere")[0] == PriceUnit.GIB
    assert crawler._page_unit("0.000011907 元/秒/GiB")[0] == PriceUnit.GIB_SECOND
    assert crawler._page_unit("1 Gbit/s", "Bandwidth")[0] == PriceUnit.OTHER
    assert crawler._page_unit("€ 5", "Setup", "")[0] == PriceUnit.OTHER
    assert crawler._page_unit("$2", "Input price (per 1M tokens)")[:2] == (PriceUnit.TOKEN, Decimal(1_000_000))
    assert crawler._page_unit("1.3 元/百万次")[:2] == (PriceUnit.REQUEST, Decimal(1_000_000))
    assert crawler._page_unit("¥ 183.2 月起 立即购买")[0] == PriceUnit.MONTH
    assert crawler._page_unit("0.5 元/时")[0] == PriceUnit.HOUR


@pytest.mark.parametrize(
    ("texts", "unit", "factor"),
    [
        (("55点/(核*小时)（0.055元/(核*小时)）",), PriceUnit.VCPU_HOUR, Decimal(1)),  # noqa: RUF001
        (("32点/(GB*小时)（0.032元/(GB*小时)）",), PriceUnit.GIB_HOUR, Decimal(1)),  # noqa: RUF001
        (("0.0770436 元/小时/核",), PriceUnit.VCPU_HOUR, Decimal(1)),
        (("0.1041元/vCPU/时", "按量计费"), PriceUnit.VCPU_HOUR, Decimal(1)),
        (("0.000021401 元/秒/核",), PriceUnit.VCPU_SECOND, Decimal(1)),
        (("0.000081元/核/秒", "单价（秒）"), PriceUnit.VCPU_SECOND, Decimal(1)),  # noqa: RUF001
        (("0.000015456 元 / GB / 秒", "**单价**"), PriceUnit.GIB_SECOND, Decimal(1)),
        (("3元/千次", "单价"), PriceUnit.REQUEST, Decimal(1000)),
        (("4 元 / 千次调用", "**单价**"), PriceUnit.REQUEST, Decimal(1000)),
        (("US$ 0.010/10,000 次请求", "按量单价 免费", "冷归档型存储"), PriceUnit.REQUEST, Decimal(10_000)),
        (("5元/万字符", "**单价**"), PriceUnit.CHARACTER, Decimal(10_000)),
        (("US$ 0.26 / 1,000 images", "Pay-As-You-Go"), PriceUnit.IMAGE, Decimal(1000)),
        (("Desensitized images: USD 4 per 10,000 images per month",), PriceUnit.IMAGE, Decimal(10_000)),
        (("0.3元/个/小时",), PriceUnit.UNIT_HOUR, Decimal(1)),
        (("0.8 元/GB/天", "按天付费", "内存"), PriceUnit.GIB_HOUR, Decimal(24)),
        (("0.23 元/天/GB", "**单价**"), PriceUnit.GIB_HOUR, Decimal(24)),
        (("10.08", "元/GB/3年（5折）", "高性能云磁盘"), PriceUnit.GIB_MONTH, Decimal(36)),  # noqa: RUF001
        (("10080", "单价（元/2年/节点）", "Kafka.g4.c2m8"), PriceUnit.MONTH, Decimal(24)),  # noqa: RUF001
        (("1001056.18元/2年", "预付费（2年，7折）"), PriceUnit.MONTH, Decimal(24)),  # noqa: RUF001
        (("10298.64", "参考价（元/个/年）", "实例"), PriceUnit.YEAR, Decimal(1)),  # noqa: RUF001
    ],
)
def test_a_page_price_per_vcpu_item_count_day_or_term_of_years_has_its_unit(
    texts: Tuple[str, ...], unit: PriceUnit, factor: Decimal
) -> None:
    assert DummyCrawler()._page_unit(*texts)[:2] == (unit, factor)


@pytest.mark.parametrize(
    ("written", "term"),
    [
        ("/3年", PriceTerm.THREE_YEARS),
        ("（2年", PriceTerm.TWO_YEARS),  # noqa: RUF001
        ("/年", PriceTerm.NONE),
        ("小时", PriceTerm.NONE),
    ],
)
def test_a_page_price_for_several_years_is_prepaid_for_that_term(written: str, term: PriceTerm) -> None:
    assert DummyCrawler()._page_term(written) == term


@pytest.mark.parametrize(
    ("text", "worked"),
    [
        ("10GB × 0.5 元/GB = 5 元", True),
        ("1个 × 0.3元/小时 × 720小时", True),
        ("450 \\* 2 = 900 元/月", True),
        ("4*0.1=0.4元", True),
        ("0.3元/个/小时", False),
        ("500<X<=600: USD 10 per column per month", False),
        ("0.6 元/秒 ； 输入时长≤输出时长：总时长= 输出时长*2", False),  # noqa: RUF001
        ("32点/(GB*小时)（0.032元/(GB*小时)）", False),  # noqa: RUF001
    ],
)
def test_a_text_working_a_cost_out_is_told_from_a_price(text: str, worked: bool) -> None:
    assert DummyCrawler()._calculation(text) is worked


def test_a_billing_example_is_no_price_a_free_row_says_so_in_any_cell_and_a_term_is_prepaid() -> None:
    page = (
        "<html><body><table><tr><th>类型</th><th>单价</th><th>说明</th></tr>"
        "<tr><td>极速型 SSD</td><td>0 元/小时/GiB</td><td>* 当前免费赠送 40 GiB 可用存储空间。</td></tr>"
        "<tr><td>公网流出流量费用</td><td>10GB × 0.5 元/GB = 5 元</td><td></td></tr>"
        "<tr><td>标准型</td><td>0.00114 元/小时/GiB</td><td></td></tr></table>"
        "<table><tr><th>规格</th><th>单价（元/2年/节点）</th></tr>"  # noqa: RUF001
        "<tr><td>Kafka.g4.c2m8</td><td>10080</td></tr></table>"
        "<p>示例二</p><p>450 \\* 2 = 900 元/月</p><p>防火墙实例费</p><p>2.5元/个/小时</p></body></html>"
    )
    crawler = DummyCrawler()
    crawler.use_prices(CloudProvider.VOLCENGINE, {}, 2.0)
    response = Response(
        url="https://x.example/billing",
        content=page.encode(),
        status=200,
        reason="OK",
        cookies={},
        headers={},
        request_headers={},
        meta={crawler.PRODUCT_PAGE_META: "弹性文件存储"},
    )

    tables = [
        (price.attributes["row"], price.price, price.unit, price.unit_factor, price.model, price.term)
        for price in crawler._product_page_prices(response)
    ]
    texts = [(price.attributes["label"], price.price, price.unit) for price in crawler._page_text_prices(response)]

    assert tables == [
        ("极速型 SSD", Decimal(0), PriceUnit.GIB_HOUR, Decimal(1), PriceModel.FREE, PriceTerm.NONE),
        ("标准型", Decimal("0.00114"), PriceUnit.GIB_HOUR, Decimal(1), PriceModel.ON_DEMAND, PriceTerm.NONE),
        ("Kafka.g4.c2m8", Decimal(10080), PriceUnit.MONTH, Decimal(24), PriceModel.COMMITMENT, PriceTerm.TWO_YEARS),
    ]
    assert ("示例二", Decimal(900), PriceUnit.MONTH) not in texts
    assert ("防火墙实例费", Decimal("2.5"), PriceUnit.UNIT_HOUR) in texts


def test_a_zero_amount_is_a_price_only_when_the_page_says_it_is_free() -> None:
    page = (
        "<html><body><table><tr><th>Plan</th><th>Monthly price</th></tr>"
        "<tr><td>Small</td><td>0.00 €</td></tr><tr><td>Medium</td><td>9.00 €</td></tr>"
        "<tr><td>Free tier</td><td>0.00 €</td></tr></table>"
        "<p>Monthly Cost</p><p>0.00 € / month</p></body></html>"
    )
    crawler = DummyCrawler()
    crawler.use_prices(CloudProvider.SCALEWAY, {}, 2.0)
    response = Response(
        url="https://x.example/cloud-server",
        content=page.encode(),
        status=200,
        reason="OK",
        cookies={},
        headers={},
        request_headers={},
        meta={crawler.PRODUCT_PAGE_META: "Cloud Server"},
    )

    tables = list(crawler._product_page_prices(response))
    texts = list(crawler._page_text_prices(response))

    assert [(price.attributes["row"], price.price, price.model) for price in tables] == [
        ("Medium", Decimal(9), PriceModel.ON_DEMAND),
        ("Free tier", Decimal(0), PriceModel.FREE),
    ]
    assert [(price.attributes["label"], price.price) for price in texts] == [("Free tier", Decimal(0))]


def test_spanned_table_cells_are_repeated_and_placeholders_skipped() -> None:
    page = (
        "<table><tr><th>Model</th><th>Tier</th><th colspan='2'>Price</th></tr>"
        "<tr><td rowspan='2'>qwen</td><td>small</td><td>$1</td><td>$2</td></tr>"
        "<tr><td>large</td><td colspan='0'></td><td>$3</td><td>$4</td></tr></table>"
    )
    response = Response(
        url="https://x.example/p",
        content=page.encode(),
        status=200,
        reason="OK",
        cookies={},
        headers={},
        request_headers={},
        meta={},
    )

    [(_, rows)] = DummyCrawler()._price_tables(response)

    assert rows == [
        ["Model", "Tier", "Price", "Price"],
        ["qwen", "small", "$1", "$2"],
        ["qwen", "large", "$3", "$4"],
    ]


def test_cloud_pricer_cells_are_read_from_their_region_attributes() -> None:
    page = (
        "<table><tr><th>Monthly Usage</th><th>Worldwide</th><th>Australia</th><th>Asia</th></tr>"
        "<tr><td>0-1 TB</td>"
        "<td cloud-pricer region='ctrl.region' rate=\"'monthly'\" eu-monthly='$0.13' us-monthly='$0.12'></td>"
        "<td>$0.19</td>"
        "<td cloud-pricer rate=\"'monthly'\" asia-monthly='$0.14' asia-hourly='$1'></td></tr>"
        "<tr><td>1-10 TB</td><td cloud-pricer rate=\"'monthly'\"></td><td>$0.18</td><td></td></tr></table>"
    )
    response = Response(
        url="https://x.example/p",
        content=page.encode(),
        status=200,
        reason="OK",
        cookies={},
        headers={},
        request_headers={},
        meta={},
    )

    [(_, rows)] = DummyCrawler()._price_tables(response)

    assert rows == [
        ["Monthly Usage", "Worldwide", "Australia", "Asia"],
        ["0-1 TB", "$0.12", "$0.19", "$0.14"],
        ["1-10 TB", "", "$0.18", ""],
    ]


def test_cloud_pricer_cells_follow_the_rate_the_page_picks_and_its_default_region() -> None:
    page = (
        "<h3>Standard machine types</h3><table><thead><tr><th>Machine type</th><th>Virtual CPUs</th>"
        "<th>Memory</th><th>Price (USD)</th><th>Preemptible price (USD)</th></tr></thead><tbody><tr>"
        "<td>n1-standard-1</td>"
        "<td cloud-pricer region='ctrl.region' rate='ctrl.rate' us-hourly='1' us-monthly='1' default='1'></td>"
        "<td cloud-pricer region='ctrl.region' rate='ctrl.rate' us-hourly='3.75GB' us-monthly='3.75GB'></td>"
        "<td cloud-pricer region='ctrl.region' rate='ctrl.rate' io-hourly='$0.0475' io-monthly='$24.2725' "
        "eu-hourly='$0.0523' eu-monthly='$26.73'></td>"
        "<td cloud-pricer region='ctrl.region' rate='ctrl.rate' eu-hourly='$0.0110' eu-monthly='$8.03'></td>"
        "</tr></tbody></table>"
    )
    response = Response(
        url="https://cloud.google.com/compute/pricing",
        content=page.encode(),
        status=200,
        reason="OK",
        cookies={},
        headers={},
        request_headers={},
        meta={},
    )

    [(_, rows)] = DummyCrawler()._price_tables(response)

    assert rows[1] == ["n1-standard-1", "1", "3.75GB", "$0.0475", "$0.0110"]


def test_the_archived_egress_cells_of_a_storage_page_give_their_us_price_per_gb() -> None:
    page = (
        "<h3>General network usage</h3><table><thead><tr><th>Monthly Usage</th>"
        "<th>Egress to Worldwide Destinations (excluding Asia &amp; Australia)<br>(per GB)</th>"
        "<th>Egress to Australia Destinations <br>(per GB)</th></tr></thead><tbody><tr><td>0-1 TB</td>"
        '<td cloud-pricer region="ctrl.region" rate="\'monthly\'" us-monthly="$0.12" eu-monthly="$0.12" '
        'syd-monthly="$0.19" ja-monthly="$0.14"></td><td>$0.19</td></tr></tbody></table>'
    )
    response = Response(
        url="https://cloud.google.com/storage/pricing",
        content=page.encode(),
        status=200,
        reason="OK",
        cookies={},
        headers={},
        request_headers={},
        meta={DummyCrawler.PRODUCT_PAGE_META: "Cloud Storage"},
    )

    crawler = DummyCrawler()
    crawler.use_prices(CloudProvider.GCP, {}, 2.0)

    egress = {str(price.attributes["column"])[:30]: price for price in crawler._product_page_prices(response)}

    worldwide = egress["Egress to Worldwide Destinatio"]
    assert (worldwide.price, worldwide.currency, worldwide.unit) == (Decimal("0.12"), "USD", PriceUnit.GIB)
    assert egress["Egress to Australia Destinatio"].price == Decimal("0.19")


def test_capacity_columns_written_as_bare_numbers_are_not_prices() -> None:
    page = (
        "<h3>按量计费</h3><table><tr><th>实例</th><th>CPU（核）</th><th>内存（GB）</th>"  # noqa: RUF001
        "<th>CPU （元/核/小时）</th><th>内存 （元/GiB/月）</th></tr>"  # noqa: RUF001
        "<tr><td>标准型 S1</td><td>4</td><td>64</td><td>0.125</td><td>29.30</td></tr></table>"
        "<h3>Standard machine types</h3><table><tr><th>Machine type</th><th>Virtual CPUs</th><th>Memory</th>"
        "<th>Price (USD)</th></tr><tr><td>n1-standard-96</td><td>96</td><td>360</td><td>$4.56</td></tr></table>"
    )
    response = Response(
        url="https://x.example/p",
        content=page.encode(),
        status=200,
        reason="OK",
        cookies={},
        headers={},
        request_headers={},
        meta={DummyCrawler.PRODUCT_PAGE_META: "Cloud Virtual Machine"},
    )

    crawler = DummyCrawler()
    crawler.use_prices(CloudProvider.TENCENT, {}, 2.0)

    found = [(str(price.attributes["column"]), price.price) for price in crawler._product_page_prices(response)]

    assert found == [
        ("CPU （元/核/小时）", Decimal("0.125")),  # noqa: RUF001
        ("内存 （元/GiB/月）", Decimal("29.30")),  # noqa: RUF001
        ("Price (USD)", Decimal("4.56")),
    ]


@pytest.mark.parametrize(
    ("cell", "column", "capacity"),
    [
        ("16", "CPU（核）", True),  # noqa: RUF001
        ("58", "vCPU （Core）", True),  # noqa: RUF001
        ("2558", "Basic Edition 16-core 64 GB ~300 ~150000 ~150", False),
        ("0.16875", "CPU 按量 （元/核/小时）", False),  # noqa: RUF001
        ("40", "系统盘-SSD（GB）", True),  # noqa: RUF001
        ("20", "峰值带宽（Mbps）", True),  # noqa: RUF001
        ("200", "SSD云磁盘（GB）", True),  # noqa: RUF001
        ("2", "有效期（年）", True),  # noqa: RUF001
        ("1.65", "云硬盘类型 SSD 云硬盘", False),
        ("0.72", "**单线日峰值带宽（元/Mbps/日）**", False),  # noqa: RUF001
        ("3", "有效期（月）", True),  # noqa: RUF001
        ("6", "Validity (months)", True),
        ("12", "购买时长/月", True),
        ("8", "CPU/核", True),
        ("32", "内存/GB", True),
        ("120", "存储（G） 存储（G）", True),  # noqa: RUF001
        ("1", "IP（个） IP（个）", True),  # noqa: RUF001
        ("0.5", "元/GB/月", False),
        ("30", "价格（元/核/月）", False),  # noqa: RUF001
        ("20", "包月价格（元/月）", False),  # noqa: RUF001
    ],
)
def test_a_capacity_header_names_no_size_of_its_own(cell: str, column: str, capacity: bool) -> None:
    assert DummyCrawler()._capacity_cell(cell, column) is capacity


def test_a_calculator_total_followed_by_its_price_per_gib_is_no_price() -> None:
    page = (
        "<html><body><h2>Block Storage</h2><p>Monthly Price</p><p>£15</p><p>£0.15/GB/mo</p>"
        "<p>Hourly Price</p><p>£0.02</p><p>£0.00/GB/hr</p><p>Archive</p><p>£4.50</p><p>/month</p></body></html>"
    )
    response = Response(
        url="https://krystal.io/cloud/storage/block-storage",
        content=page.encode(),
        status=200,
        reason="OK",
        cookies={},
        headers={},
        request_headers={},
        meta={DummyCrawler.PRODUCT_PAGE_META: "Block Storage"},
    )

    crawler = DummyCrawler()
    crawler.use_prices(CloudProvider.KRYSTAL, {}, 2.0)

    found = [(price.attributes["text"], price.unit) for price in crawler._page_text_prices(response)]

    assert found == [("£0.15/GB/mo", PriceUnit.GIB_MONTH), ("£4.50", PriceUnit.MONTH)]


def test_a_page_without_price_table_is_read_for_the_prices_in_its_text() -> None:
    page = (
        "<html><head><title>VPS from € 3 / month | X</title></head>"
        "<body><h2>Firewall</h2><p>0,9 Gbit/s</p><p>11 000 ₽/мес.</p>"
        "<p>Contact us</p><p>from €5 per month</p><p>Attacks cost</p><p>€78,000</p><p>Mail: 1€</p>"
        "<p>Disk</p><p>2 €</p><p>/month</p></body></html>"
    )
    crawler = DummyCrawler()
    crawler.use_prices(CloudProvider.SCALEWAY, {}, 2.0)
    response = Response(
        url="https://x.example/firewall",
        content=page.encode(),
        status=200,
        reason="OK",
        cookies={},
        headers={},
        request_headers={},
        meta={crawler.PRODUCT_PAGE_META: "Firewall"},
    )

    found = list(crawler._page_text_prices(response))

    assert [(price.price, price.currency, price.unit, price.attributes["label"]) for price in found] == [
        (Decimal(3), "EUR", PriceUnit.MONTH, ""),
        (Decimal(11000), "RUB", PriceUnit.MONTH, "0,9 Gbit/s"),
        (Decimal(5), "EUR", PriceUnit.MONTH, "Contact us"),
        (Decimal(2), "EUR", PriceUnit.MONTH, "Disk"),
    ]
    assert found[2].attributes["starting"] is True


async def test_the_curated_price_pages_are_requested_and_read_for_their_text() -> None:
    crawler = DummyCrawler()
    crawler.use_prices(
        CloudProvider.SCALEWAY,
        {},
        2.0,
        {"VPS": "https://x.example/vps"},
        {"VPS": ["https://x.example/vps/pricing#plans"]},
    )

    requests = [request async for request in crawler.start_requests()]
    page = requests[-1]
    response = Response(
        url=page.url,
        content=b"<html><body><p>Small</p><p>4 \xe2\x82\xac / month</p></body></html>",
        status=200,
        reason="OK",
        cookies={},
        headers={},
        request_headers={},
        meta=page.meta,
    )
    found = [item async for item in crawler._parse_prices(response) if isinstance(item, dict)]

    assert [request.url for request in requests[-1:]] == ["https://x.example/vps/pricing"]
    assert page.meta[crawler.CURATED_PAGE_META] is True
    assert [(item["model"].service, item["model"].price) for item in found] == [("VPS", Decimal(4))]


def test_a_bandwidth_is_not_an_amount_of_pounds() -> None:
    crawler = DummyCrawler()

    assert crawler._money("0-5 Gbps") is None
    assert crawler._money("100 Gbps - 150 Gbps") is None
    assert crawler._money("12 GBP") == (Decimal(12), "GBP")
    assert crawler._money("1 297,50 \u0420\u0443\u0431.") == (Decimal("1297.50"), "RUB")


def priced_page(body: str, url: str = "https://x.example/pricing") -> Response:
    return Response(
        url=url,
        content=f"<html><body>{body}</body></html>".encode(),
        status=200,
        reason="OK",
        cookies={},
        headers={},
        request_headers={},
        meta={BaseCloudCrawler.PRODUCT_PAGE_META: "Compute"},
    )


def page_keys(crawler: BaseCloudCrawler, body: str) -> Dict[str, str]:
    return {str(price.attributes["row"]): price.sku_key for price in crawler._product_page_prices(priced_page(body))}


def test_a_table_added_above_leaves_the_keys_of_the_others_unchanged() -> None:
    table = (
        "<h3>Instances</h3><table><tr><th>Type</th><th>Price</th></tr><tr><td>small</td><td>$1 / hour</td></tr></table>"
    )
    added = (
        "<h3>Storage</h3><table><tr><th>Disk</th><th>Price</th></tr><tr><td>ssd</td><td>$2 / month</td></tr></table>"
    )
    crawler = DummyCrawler()
    crawler.use_prices(CloudProvider.SCALEWAY, {}, 2.0)

    before, after = page_keys(crawler, table), page_keys(crawler, added + table)

    assert before["small"] == after["small"]
    assert before["small"].startswith("page/pricing/")
    assert after["ssd"] != after["small"]


@pytest.mark.parametrize(("status", "level"), [(404, logging.WARNING), (410, logging.WARNING), (503, logging.ERROR)])
async def test_a_removed_price_source_is_a_warning_and_keeps_its_prices(
    status: int, level: int, caplog: pytest.LogCaptureFixture
) -> None:
    crawler = DummyCrawler()
    crawler.use_prices(CloudProvider.SCALEWAY, {}, 2.0)
    response = Response(
        url="https://x.example/product-price/gone.html",
        content=b"",
        status=status,
        reason="",
        cookies={},
        headers={},
        request_headers={},
        meta={},
    )

    with caplog.at_level(logging.DEBUG):
        found = [item async for item in crawler._parse_prices(response)]

    assert found == []
    assert response.url in crawler.price_failures
    assert (response.url in crawler.price_gone) is (level == logging.WARNING)
    assert [record.levelno for record in caplog.records if "price source" in record.getMessage()] == [level]


def test_a_page_price_with_a_long_header_gets_a_short_stable_key() -> None:
    header = " ".join(["OCPU per hour Gigabyte per hour"] * 30)
    page = (
        f"<html><body><table><tr><th>Item</th><th>{header}</th></tr>"
        "<tr><td>Block Volume Performance Units</td><td>$0.0017</td></tr></table></body></html>"
    )
    crawler = DummyCrawler()
    crawler.use_prices(CloudProvider.ORACLE, {}, 2.0)
    response = Response(
        url="https://x.example/cloud/price-list/",
        content=page.encode(),
        status=200,
        reason="OK",
        cookies={},
        headers={},
        request_headers={},
        meta={crawler.PRODUCT_PAGE_META: "Block Volume"},
    )

    first = list(crawler._product_page_prices(response))
    again = list(crawler._product_page_prices(response))

    assert [price.price for price in first] == [Decimal("0.0017")]
    assert len(first[0].sku_key) <= crawler.KEY_LIMIT
    assert len(first[0].unit_raw) <= crawler.UNIT_RAW_LIMIT
    assert first[0].sku_key == again[0].sku_key


def test_a_validity_column_in_months_written_as_bare_numbers_is_no_price() -> None:
    body = (
        "<h3>外网下行流量包定价</h3><table><tr><th>资源包类型</th><th>适用地域</th><th>有效期（月）</th>"  # noqa: RUF001
        "<th>规格</th><th>售价（元）</th></tr>"  # noqa: RUF001
        "<tr><td>外网下行流量包</td><td>北京、上海</td><td>3</td><td>10GB</td><td>4.35</td></tr>"
        "<tr><td>外网下行流量包</td><td>北京、上海</td><td>3</td><td>20GB</td><td>8.7</td></tr></table>"
    )
    crawler = DummyCrawler()
    crawler.use_prices(CloudProvider.TENCENT, {}, 2.0)

    found = [(price.attributes["column"], price.price) for price in crawler._product_page_prices(priced_page(body))]

    assert found == [("售价（元）", Decimal("4.35")), ("售价（元）", Decimal("8.7"))]  # noqa: RUF001


def package_tables(*tables: List[Tuple[str, str, str, str]]) -> str:
    header = "<tr><th>资源类型</th><th>规格</th><th>单价</th><th>时长</th></tr>"
    return "".join(
        f"<h2>套餐包规格</h2><table>{header}"
        + "".join(
            f"<tr><td>{kind}</td><td>{size}</td><td>{price}</td><td>{term}</td></tr>"
            for kind, size, price, term in rows
        )
        + "</table>"
        for rows in tables
    )


def region_tabs(*regions: Tuple[str, str]) -> str:
    labels = "".join(f"<li>{region}</li>" for region, _ in regions)
    panes = "".join(
        f"<li><table><tr><th>计费项</th><th>单价（元/GB）</th></tr><tr><td>流量</td><td>{price}</td></tr></table></li>"  # noqa: RUF001
        for _, price in regions
    )
    return f"<section><div><h2>地域</h2><ul>{labels}</ul></div><ul>{panes}</ul></section>"


def keyed_prices(crawler: BaseCloudCrawler, body: str) -> Dict[str, Optional[Decimal]]:
    return {
        price.sku_key: price.price
        for price in crawler._product_page_prices(priced_page(body, "https://cloud.baidu.com/product-price/cfc.html"))
    }


@pytest.mark.parametrize(
    ("before", "after"),
    [
        (
            package_tables(
                [("资源使用量", "10万GBs", "8.25元", "1月"), ("函数调用次数", "100 万次", "0.98元", "1月")],
                [("函数调用次数", "500万次", "4.55元", "1月"), ("函数调用次数", "1000万次", "8.45元", "1月")],
                [("函数调用次数", "1亿次", "78元", "1年")],
            ),
            package_tables(
                [("函数调用次数", "500万次", "4.55元", "1月"), ("函数调用次数", "1000万次", "8.45元", "1月")],
                [("函数调用次数", "1亿次", "78元", "1年")],
            ),
        ),
        (
            region_tabs(("华北-北京", "0.8"), ("华南-广州", "0.8"), ("香港", "1.04")),
            region_tabs(("华南-广州", "0.8"), ("香港", "1.04")),
        ),
    ],
    ids=["tier-rows", "region-tabs"],
)
def test_a_row_removed_above_leaves_the_prices_of_the_others_under_their_keys(before: str, after: str) -> None:
    crawler = DummyCrawler()
    crawler.use_prices(CloudProvider.BAIDU, {}, 2.0)

    old, new = keyed_prices(crawler, before), keyed_prices(crawler, after)

    assert {key: old.get(key) for key in new} == new


def test_a_row_label_found_once_keeps_its_key_and_identical_rows_are_numbered() -> None:
    crawler = DummyCrawler()
    crawler.use_prices(CloudProvider.BAIDU, {}, 2.0)
    body = package_tables(
        [("资源使用量", "10万GBs", "8.25元", "1月"), ("外网出流量", "1GB", "0.57元", "1月")],
        [("外网出流量", "5GB", "2.66元", "1月"), ("外网出流量", "1GB", "0.57元", "1月")],
    )

    keys = list(keyed_prices(crawler, body))

    assert keys[0].endswith("/资源使用量/单价")
    assert keys[1].endswith("/外网出流量 | 1GB | 1月/单价")
    assert keys[2].endswith("/外网出流量 | 5GB | 1月/单价")
    assert keys[3] == f"{keys[1]}#1"


def test_a_promotional_banner_is_no_list_price() -> None:
    body = (
        "<h2>定价专区 - 天翼云</h2><p>爆款云服务器2核2G仅需35元/年！</p><p>云服务器2核4G特惠85.5元/3个月起！</p>"  # noqa: RUF001
        "<p>云服务器53.3元/年起，AI上云一步到位！</p><p>热门云主机122元起/年！</p><p>1C2G首购37元/年</p>"  # noqa: RUF001
        "<p>官网版</p><p>首年3880元/年 次年1280元/年</p><p>包年包月计费</p><p>1450元/月起。</p>"
    )
    crawler = DummyCrawler()
    crawler.use_prices(CloudProvider.CTYUN, {}, 2.0)

    found = [
        (price.attributes["label"], price.price, price.unit)
        for price in crawler._page_text_prices(priced_page(body, "https://www.ctyun.cn/price/"))
    ]

    assert found == [
        ("官网版", Decimal(3880), PriceUnit.YEAR),
        ("包年包月计费", Decimal(1450), PriceUnit.MONTH),
    ]
