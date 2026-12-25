from __future__ import annotations

# Standard Library Imports.
import json
import re
from decimal import Decimal
from pathlib import Path
from typing import AsyncGenerator, ClassVar, Dict, FrozenSet, Iterator, List, Optional, Tuple, Union
from urllib.parse import urljoin, urlparse

# Third Party Imports.
from pydantic import JsonValue
from scrapling.parser import Selector
from scrapling.spiders import Request, Response

# First Party Imports.
from crawler.cloud.base import BaseCloudCrawler, PriceFact, PriceFields
from crawler.cloud.civo.enums import (
    CivoFooterColumn,
    CivoJsonLdField,
    CivoPriceColumn,
    CivoPriceOption,
    CivoPricingAnchor,
    CivoPricingField,
)
from crawler.cloud.civo.flight_prices import CivoFlightPrices
from crawler.cloud.civo.price_fields import CivoPriceFields
from crawler.cloud.next_flight_data import NextFlightData
from crawler.enums import HtmlAttribute
from crawler.exception import CatalogueFormatError
from models.cloud.enums import PriceSourceKind
from models.cloud.prices.price_field_check import RawValue
from models.cloud.products.product import CloudProduct


class CivoCrawler(BaseCloudCrawler):
    """Civo catalogue crawler.

    Attributes:
        SITE_URL (ClassVar[str]): The website root, the links being relative to it.
        PRIVATE_CLOUD_URL (ClassVar[str]): The Private Cloud hub page.
        AI_URL (ClassVar[str]): The Civo AI hub page, also listing the GPU models and read for its footer.
        PRICING_URL (ClassVar[str]): The pricing page, whose navigation lists the priced services.
        FREE_CREDIT_TEXTS (ClassVar[Tuple[re.Pattern[str], ...]]): The texts of the pricing page stating the sign-up
            credit.
        LD_JSON (ClassVar[str]): The CSS selector of the JSON-LD scripts.
        GPU_CARDS (ClassVar[str]): The CSS selector of the GPU model cards of the Civo AI hub.
        PRICING_NAV (ClassVar[str]): The CSS selector of the navigation entries of the former pricing page.
        PRICING_SECTIONS (ClassVar[str]): The CSS selector of the headers of the priced sections of the current
            pricing page (their title and description).
        FOOTER_COLUMNS (ClassVar[FrozenSet[CivoFooterColumn]]): The footer columns listing products.
        FOOTER_NOT_PRODUCT (ClassVar[re.Pattern[str]]): The footer links which are not product pages.
        URL_ALIASES (ClassVar[Dict[str, str]]): The short paths redirecting to a product page, by redirected path.
        PRICING_PAGES (ClassVar[Dict[str, str]]): The product page path covering a pricing anchor, by
            `CivoPricingAnchor`.
        PRICING_NOT_PRODUCT (ClassVar[FrozenSet[CivoPricingAnchor]]): The pricing anchors which are not products.
        HUB_CATEGORIES (ClassVar[Dict[str, CivoFooterColumn]]): The category of the products of each hub page, by
            hub page: the label of its footer column.
        PRICE_CURRENCY (ClassVar[str]): The currency of the pricing page.
        PRICE_VALUE (ClassVar[str]): The CSS selector of a price of a former table cell (`data-option` hourly or
            monthly).
        OPTION_ATTRIBUTE (ClassVar[str]): The attribute of a price telling whether it is hourly or monthly.
        AMOUNT (ClassVar[re.Pattern[str]]): A written price, e.g. `$1,883.40`.
        TERM_ID (ClassVar[re.Pattern[str]]): The id of a commitment price container, e.g. `12_months`.
        PRICING_SECTION (ClassVar[str]): The id of the former pricing page container (not a service).
        PRODUCT_PAGE_PRICES (ClassVar[bool]): The catalogue product pages are read too, for their price tables.
        PAGE_TEXT_PRICES (ClassVar[bool]): A product page without price table is read for the prices in its text.
        flight (NextFlightData): The reader of the Next.js flight data of the pricing page.
        price_fields (CivoPriceFields): The builder of the fields of the prices, shared by both markups.
        flight_prices (CivoFlightPrices): The reader of the pricing data of the current pricing page.

    Notes:
        The main source is the JSON-LD service of the three hub pages (https://www.civo.com/public-cloud,
        `/private-cloud` and `/ai`): its offer catalogue (`hasOfferCatalog.itemListElement`) gives the name,
        description and URL of each product. The Civo AI hub also lists the GPU models as cards. The pricing
        page adds the priced services without a product page (Object Store), the other ones being covered by their
        product pages: the entries of its navigation (the former page), else its priced sections (the current page,
        since December 2026), anchored as the former entries so that the product URLs stay the same
        (`/pricing#object-store`). Last, the footer columns "Public Cloud", "Private Cloud" and "Civo AI"
        link to the remaining product pages, read for their description and named after the footer label.
        A hub product is filed under its hub (`HUB_CATEGORIES`, e.g. `Civo AI`), a footer product under its footer
        columns, a priced service under none (the pricing navigation is not grouped).
        The JSON-LD links are short paths redirecting to the product pages: they are replaced by the product page
        URLs, and compared with them, through `URL_ALIASES`.
        In price mode it reads the pricing page (`PRICING_URL`, in dollars). The current page (a Next.js page since
        December 2026) renders its tables for one zone, hourly and for one commitment term only: its whole price list
        is read from its flight data (`CivoFlightPrices`). A page without it (the former markup, kept by the
        Internet Archive) is read from its tables: each row has an hourly and a monthly price (`data-option`), on
        demand and, for a GPU, per commitment term (`6_months` to `36_months`), its service and group being the ids
        of its sections. Both give the same keys and fields (`CivoPriceFields`). A storage row is priced per GB, the
        free traffic as free.
        The same page states the sign-up credit (`FREE_CREDIT_TEXTS`, `Sign up and get $250 free credits`), read as
        a credit offer of the page without duration (the page and the documentation only say it expires).
    """

    SITE_URL: ClassVar[str] = "https://www.civo.com/"
    PRIVATE_CLOUD_URL: ClassVar[str] = "https://www.civo.com/private-cloud"
    AI_URL: ClassVar[str] = "https://www.civo.com/ai"
    PRICING_URL: ClassVar[str] = "https://www.civo.com/pricing"
    FREE_CREDIT_TEXTS: ClassVar[Tuple[re.Pattern[str], ...]] = (
        re.compile(r"get \$\s?\d[\d,]* (?:in )?free credits?", re.IGNORECASE),
    )
    LD_JSON: ClassVar[str] = 'script[type="application/ld+json"]::text'
    GPU_CARDS: ClassVar[str] = "div[data-card] article a[href]"
    PRICING_NAV: ClassVar[str] = "aside.pricing-nav a.pricing-nav-item"
    PRICING_SECTIONS: ClassVar[str] = "section[id] > header"
    FOOTER_COLUMNS: ClassVar[FrozenSet[CivoFooterColumn]] = frozenset(
        {CivoFooterColumn.PUBLIC_CLOUD, CivoFooterColumn.PRIVATE_CLOUD, CivoFooterColumn.CIVO_AI}
    )
    FOOTER_NOT_PRODUCT: ClassVar[re.Pattern[str]] = re.compile(r"^/pricing\b")
    URL_ALIASES: ClassVar[Dict[str, str]] = {
        "/kubernetes": "/public-cloud/kubernetes",
        "/compute": "/public-cloud/compute",
        "/databases": "/public-cloud/databases",
        "/load-balancers": "/public-cloud/load-balancers",
        "/features/block-storage": "/public-cloud/block-storage",
        "/civostack-enterprise": "/private-cloud/civostack-enterprise",
        "/flexcore": "/private-cloud/flexcore",
        "/vmware-alternative": "/private-cloud/vmware-alternative",
        "/ai/kubernetes": "/ai/kubernetes-gpu",
        "/ai/compute": "/ai/gpu-compute",
    }
    PRICING_PAGES: ClassVar[Dict[str, str]] = {
        CivoPricingAnchor.KUBERNETES: "/public-cloud/kubernetes",
        CivoPricingAnchor.COMPUTE_INSTANCES: "/public-cloud/compute",
        CivoPricingAnchor.DATABASES: "/public-cloud/databases",
        CivoPricingAnchor.LOAD_BALANCERS: "/public-cloud/load-balancers",
        CivoPricingAnchor.VOLUMES: "/public-cloud/block-storage",
        CivoPricingAnchor.NVIDIA_GPUS: "/ai/cloud-gpu",
    }
    PRICING_NOT_PRODUCT: ClassVar[FrozenSet[CivoPricingAnchor]] = frozenset({CivoPricingAnchor.DATA_TRANSFER})
    HUB_CATEGORIES: ClassVar[Dict[str, CivoFooterColumn]] = {
        "https://www.civo.com/public-cloud": CivoFooterColumn.PUBLIC_CLOUD,
        PRIVATE_CLOUD_URL: CivoFooterColumn.PRIVATE_CLOUD,
        AI_URL: CivoFooterColumn.CIVO_AI,
    }

    PRODUCT_PAGE_PRICES: ClassVar[bool] = True
    PAGE_TEXT_PRICES: ClassVar[bool] = True
    name = "civo"
    catalogue_url: ClassVar[str] = "https://www.civo.com/public-cloud"
    complement_urls: ClassVar[Tuple[str, ...]] = (PRIVATE_CLOUD_URL, AI_URL, PRICING_URL)
    name_prefixes: ClassVar[Tuple[str, ...]] = ("Civo ",)
    PRICE_CURRENCY: ClassVar[str] = "USD"
    PRICE_VALUE: ClassVar[str] = ".price-value[data-option]"
    OPTION_ATTRIBUTE: ClassVar[str] = "data-option"
    AMOUNT: ClassVar[re.Pattern[str]] = re.compile(r"\$\s*([\d,]+(?:\.\d+)?)")
    TERM_ID: ClassVar[re.Pattern[str]] = re.compile(r"^(\d+)_months$")
    PRICING_SECTION: ClassVar[str] = "pricing"

    def __init__(self, crawldir: Optional[Union[str, Path]] = None, interval: float = 300.0) -> None:
        """Initialize the crawler.

        Args:
            crawldir (Optional[Union[str, Path]]): Directory for checkpoint files, enabling pause/resume.
            interval (float): Seconds between periodic checkpoint saves.
        """
        super().__init__(crawldir=crawldir, interval=interval)
        self.flight = NextFlightData(self.name, self.logger)
        self.price_fields = CivoPriceFields(self.PRICE_CURRENCY, self.PRICING_URL, self.logger)
        self.flight_prices = CivoFlightPrices(self.price_fields, self.logger)

    ############################
    # Internal Helpers Methods #
    ############################

    def _url_key(self, url: str) -> str:
        """Compare the short paths with the product pages they redirect to, and the pricing anchors apart.

        Args:
            url (str): The absolute product URL.

        Returns:
            str: The URL key of the product page, e.g. `civo.com/public-cloud/databases` for `/databases`, with the
                anchor for the pricing page entries (`civo.com/pricing#object-store`).
        """
        link = urlparse(url.casefold())
        path = link.path.rstrip("/")
        path = self.URL_ALIASES.get(path, path)
        anchor = f"#{link.fragment}" if path == "/pricing" and link.fragment else ""
        return f"{link.netloc.removeprefix('www.')}{path}{anchor}"

    def _canonical_url(self, link: str) -> str:
        """Get the product page URL of a JSON-LD link, which may be a short path redirecting to it.

        Args:
            link (str): The absolute or relative link.

        Returns:
            str: The absolute product page URL, e.g. `https://www.civo.com/public-cloud/databases` for `/databases`.
        """
        url = urljoin(self.SITE_URL, link)
        path = urlparse(url).path.rstrip("/")
        return urljoin(self.SITE_URL, self.URL_ALIASES[path]) if path in self.URL_ALIASES else url

    def _offer_catalogues(self, response: Response) -> Iterator[List[JsonValue]]:
        """Find the offer catalogues of the JSON-LD scripts of a hub page.

        Args:
            response (Response): The hub page.

        Yields:
            List[JsonValue]: The `itemListElement` list of each offer catalogue.
        """
        for raw in response.css(self.LD_JSON).getall():
            try:
                data: JsonValue = json.loads(str(raw))
            except json.JSONDecodeError as e:
                self.logger.debug("Skipping a JSON-LD script of %s which is not JSON: %s", response.url, e)
                continue
            for node in self._walk_objects(data):
                items = self._as_object(node.get(CivoJsonLdField.HAS_OFFER_CATALOG)).get(
                    CivoJsonLdField.ITEM_LIST_ELEMENT
                )
                if isinstance(items, list):
                    self.logger.debug(
                        "Offer catalogue %r of %s: %d entries.",
                        node.get(CivoJsonLdField.NAME),
                        response.url,
                        len(items),
                    )
                    yield items

    def _offer_products(self, response: Response, categories: List[str]) -> Iterator[CloudProduct]:
        """Extract the products of the JSON-LD offer catalogues of a hub page.

        Args:
            response (Response): The hub page.
            categories (List[str]): The categories of the products of the hub.

        Yields:
            Iterator[CloudProduct]: Each valid product of the offer catalogues.
        """
        catalogues = 0
        found = 0
        for items in self._offer_catalogues(response):
            catalogues += 1
            for item in items:
                fields = self._as_object(item)
                name, description = (
                    self._as_text(fields.get(CivoJsonLdField.NAME)),
                    self._as_text(fields.get(CivoJsonLdField.DESCRIPTION)),
                )
                url = self._canonical_url(link) if (link := self._as_text(fields.get(CivoJsonLdField.URL))) else None
                if product := self._build_product(name, description, url, categories=categories):
                    found += 1
                    yield product
        if not catalogues:
            self.logger.debug("The %s page %s embeds no JSON-LD offer catalogue.", self.name, response.url)
        self.logger.debug("%d valid products in the %d offer catalogues of %s.", found, catalogues, response.url)

    def _gpu_products(self, response: Response, categories: List[str]) -> Iterator[CloudProduct]:
        """Extract the GPU models of the cards of a hub page (only the Civo AI hub has some).

        Args:
            response (Response): The hub page.
            categories (List[str]): The categories of the products of the hub.

        Yields:
            Iterator[CloudProduct]: Each valid GPU model.
        """
        cards = response.css(self.GPU_CARDS)
        self.logger.debug("%d GPU cards in %s.", len(cards), response.url)
        for card in cards:
            name, description = card.css("h3").first, card.css("p").first
            if product := self._build_product(
                name.get_all_text(separator=" ", strip=True) if name is not None else None,
                description.get_all_text(separator=" ", strip=True) if description is not None else None,
                urljoin(self.SITE_URL, card.attrib.get(HtmlAttribute.HREF, "")),
                categories=categories,
            ):
                yield product

    def _hub_categories(self, response: Response) -> List[str]:
        """Get the categories of the products of a hub page.

        Args:
            response (Response): The hub page.

        Returns:
            List[str]: The category of the hub, e.g. `["Public Cloud"]`, empty for another page.
        """
        hubs = {self._url_key(url): label for url, label in self.HUB_CATEGORIES.items()}
        label = hubs.get(self._url_key(response.url))
        if label is None:
            self.logger.debug("The %s page %s is not a hub, its products are uncategorized.", self.name, response.url)
        return [label] if label else []

    def _hub_products(self, response: Response) -> Iterator[CloudProduct]:
        """Extract the products of a hub page: its JSON-LD offer catalogue, then its GPU cards, filed under the hub.

        Args:
            response (Response): The hub page.

        Yields:
            Iterator[CloudProduct]: Each valid product of the page.
        """
        categories = self._hub_categories(response)
        self.logger.debug("Extracting the %s hub products of %s under %s.", self.name, response.url, categories)
        yield from self._offer_products(response, categories)
        yield from self._gpu_products(response, categories)

    def _nav_entries(self, response: Response) -> List[Tuple[str, Optional[str], Optional[str]]]:
        """Read the entries of the navigation of the former pricing page.

        Args:
            response (Response): The pricing page.

        Returns:
            List[Tuple[str, Optional[str], Optional[str]]]: The anchor, title and description of each entry, e.g.
                `#object-store`, `Object Store`, `An S3 compatible object storage solution.`.
        """
        entries: List[Tuple[str, Optional[str], Optional[str]]] = []
        for entry in response.css(self.PRICING_NAV):
            title, description = entry.css("h4").first, entry.css("p").first
            entries.append(
                (
                    entry.attrib.get(HtmlAttribute.HREF, ""),
                    title.get_all_text(separator=" ", strip=True) if title is not None else None,
                    description.get_all_text(separator=" ", strip=True) if description is not None else None,
                )
            )
        self.logger.debug("%d former pricing navigation entries in %s.", len(entries), response.url)
        return entries

    def _section_entries(self, response: Response) -> List[Tuple[str, Optional[str], Optional[str]]]:
        """Read the priced sections of the current pricing page, anchored as the former navigation entries.

        Args:
            response (Response): The pricing page.

        Returns:
            List[Tuple[str, Optional[str], Optional[str]]]: The former anchor (the slug of the section title, e.g.
                `#object-store` for the section `objectStore` titled `Object Store`), title and description of each
                section.
        """
        entries: List[Tuple[str, Optional[str], Optional[str]]] = []
        for header in response.css(self.PRICING_SECTIONS):
            title, description = header.css("h2").first, header.css("p").first
            name = title.get_all_text(separator=" ", strip=True) if title is not None else None
            entries.append(
                (
                    f"#{self.flight_prices.slug(name or '')}",
                    name,
                    description.get_all_text(separator=" ", strip=True) if description is not None else None,
                )
            )
        self.logger.debug("%d pricing sections in %s.", len(entries), response.url)
        return entries

    def _pricing_products(self, response: Response) -> Iterator[CloudProduct]:
        """Extract the priced services of the pricing page which have no product page.

        Args:
            response (Response): The pricing page.

        Yields:
            Iterator[CloudProduct]: Each valid priced service without product page, e.g. Object Store.
        """
        for anchor, name, description in [*self._nav_entries(response), *self._section_entries(response)]:
            if anchor in self.PRICING_NOT_PRODUCT:
                self.logger.debug("Skipping the pricing entry %r, not a product.", name)
                continue
            if anchor in self.PRICING_PAGES:
                self.logger.debug("Skipping the pricing entry %r, covered by %s.", name, self.PRICING_PAGES[anchor])
                continue
            if product := self._build_product(name, description, urljoin(self.PRICING_URL, anchor)):
                yield product

    def _footer_links(self, response: Response) -> List[Tuple[str, str, List[str]]]:
        """Gather the product pages of the footer product columns with all the columns linking them.

        Args:
            response (Response): A page of the website.

        Returns:
            List[Tuple[str, str, List[str]]]: The first URL and footer label of each product page, in order, and the
                columns of all its links (matched by URL key).
        """
        links: Dict[str, Tuple[str, str, List[str]]] = {}
        for heading in response.css("footer h3.footer-heading"):
            column = self._clean_text(heading.get_all_text(separator=" ", strip=True))
            if column not in self.FOOTER_COLUMNS or heading.parent is None:
                continue
            for link in heading.parent.css("a.footer-link"):
                label = self._clean_text(link.get_all_text(separator=" ", strip=True))
                url = urljoin(self.SITE_URL, link.attrib.get(HtmlAttribute.HREF, ""))
                if self.FOOTER_NOT_PRODUCT.search(urlparse(url).path):
                    self.logger.debug("Skipping the footer link %r (%s), not a product page.", label, url)
                    continue
                columns = links.setdefault(self._url_key(url), (url, label, []))[2]
                if column not in columns:
                    columns.append(column)
        return list(links.values())

    def _footer_requests(self, response: Response) -> List[Request]:
        """Request the product pages of the footer product columns which were not streamed yet.

        Args:
            response (Response): A page of the website.

        Returns:
            List[Request]: The product page requests, named after the footer labels, filed under their footer
                columns (`PRODUCT_CATEGORIES` meta).
        """
        requests: List[Request] = []
        for url, label, columns in self._footer_links(response):
            if (request := self._product_page_request(url, label, categories=columns)) is not None:
                requests.append(request)
        self.logger.info("%d %s product pages to read from the footer of %s.", len(requests), self.name, response.url)
        return requests

    def _row_specs(self, headers: List[str], cells: List[str]) -> Dict[str, RawValue]:
        """Read the hardware of a row of a former pricing table.

        Args:
            headers (List[str]): The headers of its table.
            cells (List[str]): Its cells.

        Returns:
            Dict[str, RawValue]: Its `vcpu`, `memory_gib` and `storage_gib`, those stated.
        """
        columns = dict(zip(headers, cells, strict=False))
        return self.price_fields.specs(
            columns.get(CivoPriceColumn.CPU) or columns.get(CivoPriceColumn.VCPU) or "",
            columns.get(CivoPriceColumn.RAM, ""),
            columns.get(CivoPriceColumn.STORAGE, ""),
        )

    def _value_fields(
        self, value: Selector, row: Dict[str, RawValue], group: str, plain: List[str]
    ) -> Optional[PriceFields]:
        """Read one price of a row of a former table: hourly or monthly, on demand or for a commitment term.

        Args:
            value (Selector): The price element (`data-option` hourly or monthly).
            row (Dict[str, RawValue]): The fields of the row.
            group (str): The table group of the row.
            plain (List[str]): The cells of the row which are not prices (its identity).

        Returns:
            Optional[PriceFields]: The fields of the price, `None` when not stated (`N/A`) or of an unknown option.
        """
        written = value.attrib.get(self.OPTION_ATTRIBUTE) or ""
        amount = self.AMOUNT.search(" ".join(value.css("::text").getall()))
        if amount is None or written not in tuple(CivoPriceOption):
            self.logger.debug(
                "The %s %s price of the row %r is not stated, skipped.", self.name, written, " | ".join(plain)
            )
            return None
        term = next(
            (
                match[1]
                for ident in value.xpath("ancestor::div[@id]/@id").getall()
                if (match := self.TERM_ID.match(ident))
            ),
            None,
        )
        return self.price_fields.price(
            row, group, plain, CivoPriceOption(written), Decimal(amount[1].replace(",", "")), term
        )

    def _table_fields(self, table: Selector) -> Iterator[PriceFields]:
        """Read the prices of a table of the former pricing page.

        Args:
            table (Selector): The table.

        Yields:
            PriceFields: For each row, the fields of an hourly and a monthly price, on demand and per commitment term
                (a GPU), per GiB for a storage row, a free row as free.
        """
        ids = table.xpath("ancestor::*[@id]/@id").getall()
        group = ids[-1] if ids else self.PRICING_SECTION
        section = ids[-2] if len(ids) > 1 and ids[-2] != self.PRICING_SECTION else group
        heading = self._clean_text(" ".join(table.xpath("preceding::h3[1]//text()").getall()))
        headers = [self._clean_text(" ".join(cell.css("::text").getall())) for cell in table.css("thead th")]
        rows = table.css("tbody tr")
        if not rows:
            self.logger.warning("The %s pricing table %r of the group %s has no row.", self.name, heading, group)
        self.logger.debug("Reading the %d rows of the %s pricing table %r (%s).", len(rows), self.name, heading, group)
        for line in rows:
            cells = line.css("td")
            texts = [self._clean_text(" ".join(cell.css("::text").getall())) for cell in cells]
            plain = [text for cell, text in zip(cells, texts, strict=True) if not cell.css(self.PRICE_VALUE)]
            row = self.price_fields.row(section, group, plain, heading, self._row_specs(headers, texts))
            values = line.css(self.PRICE_VALUE)
            if not values and texts and self.price_fields.is_free(texts[-1]):
                yield self.price_fields.free(row, group, plain[0] if plain else group)
            for value in values:
                if (fields := self._value_fields(value, row, group, plain)) is not None:
                    yield fields

    def _page_fields(self, response: Response) -> Tuple[str, Iterator[PriceFields]]:
        """Pick the reader of the pricing page: its pricing data, else its former tables.

        Args:
            response (Response): The pricing page.

        Returns:
            Tuple[str, Iterator[PriceFields]]: What is read (for the logs) and the fields of its prices.

        Raises:
            CatalogueFormatError: If the page has neither pricing data nor table.
        """
        pricing = self.flight.find(self.flight.rows(response), CivoPricingField.ZONES)
        if pricing is not None:
            self.logger.debug("The Civo pricing page %s embeds its pricing data.", response.url)
            return "the pricing data", self.flight_prices.prices(pricing)
        tables = response.css("table")
        if not tables:
            self.logger.error("The Civo pricing page %s has neither pricing data nor table.", response.url)
            raise CatalogueFormatError(self.name, response.url, "the pricing page has neither pricing data nor table")
        self.logger.debug(
            "The Civo pricing page %s has no pricing data: its %d tables are read.", response.url, len(tables)
        )
        return f"{len(tables)} tables", (fields for table in tables for fields in self._table_fields(table))

    async def _price_requests(self) -> AsyncGenerator[Request]:
        """Request the pricing page.

        Yields:
            Request: The request of the pricing page.
        """
        self.logger.info("Reading the Civo prices from %s.", self.PRICING_URL)
        yield self._price_request(self.PRICING_URL)

    async def _extract_prices(self, response: Response) -> AsyncGenerator[PriceFact]:
        """Read the prices of the pricing page.

        Args:
            response (Response): The pricing page.

        Yields:
            PriceFact: The prices of its pricing data (else of its former tables), then the sign-up credit it states.

        Raises:
            CatalogueFormatError: If the page has neither pricing data nor table.
        """
        source, prices = self._page_fields(response)
        found = 0
        for fields in prices:
            if (fact := self._price_fact(fields)) is not None:
                found += 1
                yield fact
        credit = self._page_credit(
            response, self.FREE_CREDIT_TEXTS, {"source_url": self.PRICING_URL, "source_kind": PriceSourceKind.PAGE}
        )
        if credit is not None:
            found += 1
            yield credit
        self._record_price_source(self.PRICING_URL, found)
        self.logger.info("The Civo pricing page is read: %d prices of %s.", found, source)

    ############################
    # Publicly Exposed Methods #
    ############################

    def extract_products(self, response: Response) -> Iterator[CloudProduct]:
        """Extract the products of a hub page or of the pricing page.

        Args:
            response (Response): The hub page or the pricing page.

        Returns:
            Iterator[CloudProduct]: The valid products of the page.
        """
        if self._url_key(response.url) == self._url_key(self.PRICING_URL):
            self.logger.debug("Extracting the %s products of the pricing page %s.", self.name, response.url)
            return self._pricing_products(response)
        return self._hub_products(response)

    async def parse(self, response: Response) -> AsyncGenerator[Union[Dict[str, JsonValue], Request]]:
        """Stream the products of a page, then request the footer product pages from the Civo AI hub.

        Args:
            response (Response): A hub page, the pricing page or a product page.

        Yields:
            Union[Dict[str, JsonValue], Request]: Each product not streamed yet, then the product page requests.

        Raises:
            EmptyCatalogueError: If a hub page or the pricing page holds no valid product.
        """
        async for item in super().parse(response):
            yield item
        if self.PRODUCT_PAGE not in response.meta and self._url_key(response.url) == self._url_key(self.AI_URL):
            self.logger.debug("Requesting the %s footer product pages of the AI hub %s.", self.name, response.url)
            for request in self._footer_requests(response):
                yield request
