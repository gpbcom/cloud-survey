from __future__ import annotations

# Standard Library Imports.
import re
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import AsyncGenerator, ClassVar, Dict, FrozenSet, Iterator, List, Optional, Tuple, Union
from urllib.parse import urljoin

# Third Party Imports.
from pydantic import JsonValue
from scrapling.spiders import Request, Response

# First Party Imports.
from crawler.cloud.base import BaseCloudCrawler, PriceFact
from crawler.cloud.cloudru.enums import (
    CloudRuCatalogueTab,
    CloudRuProductField,
    CloudRuTariffColumn,
    CloudRuTariffField,
    CloudRuTariffPeriod,
    CloudRuTariffUnit,
)
from crawler.cloud.next_flight_data import NextFlightData
from crawler.exception import CatalogueFormatError
from models.cloud.enums import FreeTierKind, PriceModel, PriceSourceKind, PriceTerm, PriceUnit
from models.cloud.prices.facts.free_tier import FreeTier
from models.cloud.prices.facts.service_price import ServicePrice
from models.cloud.prices.price_field_check import RawValue
from models.cloud.products.product import CloudProduct


class CloudRuCrawler(BaseCloudCrawler):
    """Cloud.ru (formerly SberCloud) catalogue crawler.

    Attributes:
        SITE_URL (ClassVar[str]): The website root, the product links being relative to it.
        PRODUCT_PATH (ClassVar[str]): The path of a product page, filled with the product slug.
        MARKETING_CATEGORIES (ClassVar[FrozenSet[CloudRuCatalogueTab]]): The slugs of the catalogue tabs which are
            selections, not categories (`Популярное`).
        name (str): The crawler name.
        catalogue_url (ClassVar[str]): The services catalogue page.
        TARIFFS_URL (ClassVar[str]): The tariffs home page, whose navigation lists every tariff document.
        FREE_URL (ClassVar[str]): The rules of the Evolution free tier promotion.
        FREE_SERVICES (ClassVar[str]): The XPath of the services of the standard package (the first list after the
            paragraph defining the quota), the partner package left out.
        FREE_SERVICE_NAME (ClassVar[str]): The CSS selector of the name of a service of the list.
        FREE_QUOTAS (ClassVar[str]): The XPath of the quotas of a service (the first paragraph of each item of its
            nested list).
        FREE_MONTHLY (ClassVar[re.Pattern[str]]): The words of a quota renewed every month.
        DOCUMENTS_URL (ClassVar[str]): The root of the tariff document paths.
        SKIPPED_PATHS (ClassVar[re.Pattern[str]]): The navigation entries which are not tariff documents (indexes,
            archive, contents).
        SERVICE_TITLE (ClassVar[re.Pattern[str]]): The service named by a document title, between guillemets.
        EFFECTIVE (ClassVar[re.Pattern[str]]): The date a document takes effect, e.g. `14 октября 2026`.
        MONTHS (ClassVar[Dict[str, int]]): The months of the year, by their genitive name.
        INSTANCE (ClassVar[re.Pattern[str]]): The vCPUs and memory of an instance, e.g. `12vCPU/24GB RAM`.
        FLAVOR (ClassVar[re.Pattern[str]]): The flavor code ending an instance name, e.g. `(p2s.8xlarge.8.linux)`.
        NAME_LIMIT (ClassVar[int]): The longest instance type kept, a longer name being replaced by its flavor code.
        UNITS (ClassVar[Dict[Tuple[CloudRuTariffUnit, CloudRuTariffPeriod], Tuple[PriceUnit, Decimal]]]): The unit
            of a price by its unit and billing period, and the normalized units in one.
        TRAFFIC (ClassVar[re.Pattern[str]]): A row pricing a volume sent (traffic, a download): per GiB sent, whatever
            its billing period, not per GiB stored.
        TRAFFIC_TIER (ClassVar[re.Pattern[str]]): The volume band of a traffic row (`от 51200 до 153600 ГБ`).
        TRAFFIC_PACKAGE (ClassVar[re.Pattern[str]]): A prepaid traffic package and its volume (`пакета ... 100 ТБ`).
        TIB_GIB (ClassVar[Decimal]): The GiB in a TiB.
        PRICE_CURRENCY (ClassVar[str]): The currency of the prices.
        REGION (ClassVar[str]): The region of the prices (Russia).
        GRID_HEADER_ROWS (ClassVar[str]): The XPath of the header row of each HTML price grid of a document.
        GRID_HEADERS (ClassVar[str]): The XPath of the column headers of a header row.
        GRID_ROWS (ClassVar[str]): The XPath of the body rows of the grid of a header row (under its parent).
        GRID_CELLS (ClassVar[str]): The XPath of the cells of a body row, in column order.
        UNIT_SEPARATOR (ClassVar[str]): The separator of the unit and the period in a grid cell (`шт. / час`).
        SERVICE_META (ClassVar[str]): The request meta holding the service of a document.
        VAT_ATTRIBUTE (ClassVar[str]): The attribute telling whether the price includes the VAT.
        VAT_EXCLUDED (ClassVar[str]): The prices kept exclude it.
        flight (NextFlightData): The reader of the Next.js flight data of the pages.
        PRODUCT_PAGE_PRICES (ClassVar[bool]): The catalogue product pages are read too, for their prices.
        PAGE_TEXT_PRICES (ClassVar[bool]): A product page without price table is read for the prices in its text.

    Notes:
        The https://cloud.ru/products page is rendered by the Next.js App Router (no `__NEXT_DATA__` script): its
        product grid is drawn in the browser from the flight data of the page (see `NextFlightData`), which
        holds the whole catalogue in an object with a `categories` list (the catalogue tabs) and a `products` list.
        Each product gives its name (`title`), its description, its page (`customLink`, else
        `/products/<slug>`) and its tabs (`categories`, e.g. `Инфраструктура`), kept as written (in Russian). The
        `Популярное` tab is a selection of products, not a category: it is left out. The catalogue taxonomy is flat
        (no sub-category). The cloud platform of each product (`productPlatforms`: Evolution, Advanced,
        Облако VMware) is another filter of the page, already part of most product names: it is not a category. A
        product listed several times gets the categories of all its entries. The products marked unavailable are
        skipped. The page gives no date, and the sitemap dates every page with its generation day: the products are
        not dated.
        In price mode it reads the tariff documents (the appendices of the contract): the navigation of the tariffs
        home page lists them by platform (Evolution, Advanced, VMware, ML Space, CRS), each document being a page
        drawing its price tables as HTML grids (`role="row"`, `role="columnheader"`, `role="cell"`, since
        December 2026, the unit and period in one column), or, in the earlier captures, whose flight data holds them
        (`columnDefinitions` and `data`). A row gives the service or
        resource priced, its unit and billing period, and its price in rubles with and without VAT. The price
        without VAT is kept (the other being an attribute), with the date the document takes effect. Each
        document is a source.
        The free offers are read from the rules of the Evolution free tier promotion (`FREE_URL`, a source of its
        own): one always-free row per quota of the standard package (e.g. `15 GB` of Object Storage standard
        storage), renewed every month when its service paragraph says so, the promotion and its end date in the
        rules (not in the rows). The 4,000 bonus rubles for an individual binding a card are another promotion.
    """

    SITE_URL: ClassVar[str] = "https://cloud.ru/"
    PRODUCT_PATH: ClassVar[str] = "/products/{slug}"
    MARKETING_CATEGORIES: ClassVar[FrozenSet[CloudRuCatalogueTab]] = frozenset({CloudRuCatalogueTab.POPULAR})
    TARIFFS_URL: ClassVar[str] = "https://cloud.ru/documents/tariffs/index"
    FREE_URL: ClassVar[str] = "https://cloud.ru/documents/promotions/active/evolution-free-tier"
    FREE_SERVICES: ClassVar[str] = (
        '//p[contains(., "Квоты (Free Tier)")'
        ' and substring(normalize-space(.), string-length(normalize-space(.))) = ":"]'
        "/following::ul[1]/li"
    )
    FREE_SERVICE_NAME: ClassVar[str] = 'span[data-test-id="command-HtmlTransformer"]'
    FREE_QUOTAS: ClassVar[str] = "./ul/li/p[1]"
    FREE_MONTHLY: ClassVar[re.Pattern[str]] = re.compile(r"каждого месяца")
    DOCUMENTS_URL: ClassVar[str] = "https://cloud.ru/documents"
    SKIPPED_PATHS: ClassVar[re.Pattern[str]] = re.compile(r"/index$|/archive|/doc-contents")
    SERVICE_TITLE: ClassVar[re.Pattern[str]] = re.compile(r"«(?P<service>.+)»")
    EFFECTIVE: ClassVar[re.Pattern[str]] = re.compile(
        r"Вступление в силу:\s*(?P<day>\d{1,2})\s+(?P<month>\w+)\s+(?P<year>\d{4})"
    )
    MONTHS: ClassVar[Dict[str, int]] = {
        "января": 1,
        "февраля": 2,
        "марта": 3,
        "апреля": 4,
        "мая": 5,
        "июня": 6,
        "июля": 7,
        "августа": 8,
        "сентября": 9,
        "октября": 10,
        "ноября": 11,
        "декабря": 12,
    }
    INSTANCE: ClassVar[re.Pattern[str]] = re.compile(
        r"(?P<cpu>\d+)\s*vCPU\W+(?P<ram>\d+(?:[.,]\d+)?)\s*(?:GB|ГБ)\s*RAM", re.IGNORECASE
    )
    FLAVOR: ClassVar[re.Pattern[str]] = re.compile(r"\((?P<flavor>[\w.-]+)\)\s*$")
    NAME_LIMIT: ClassVar[int] = 120
    UNITS: ClassVar[Dict[Tuple[CloudRuTariffUnit, CloudRuTariffPeriod], Tuple[PriceUnit, Decimal]]] = {
        (CloudRuTariffUnit.PIECE, CloudRuTariffPeriod.HOUR): (PriceUnit.UNIT_HOUR, Decimal(1)),
        (CloudRuTariffUnit.PIECE, CloudRuTariffPeriod.DAY): (PriceUnit.UNIT_HOUR, Decimal(24)),
        (CloudRuTariffUnit.PIECE, CloudRuTariffPeriod.MONTH): (PriceUnit.UNIT_MONTH, Decimal(1)),
        (CloudRuTariffUnit.PIECE, CloudRuTariffPeriod.YEAR): (PriceUnit.UNIT_MONTH, Decimal(12)),
        (CloudRuTariffUnit.PIECE, CloudRuTariffPeriod.ONCE): (PriceUnit.UNIT, Decimal(1)),
        (CloudRuTariffUnit.GB, CloudRuTariffPeriod.HOUR): (PriceUnit.GIB_HOUR, Decimal(1)),
        (CloudRuTariffUnit.GB, CloudRuTariffPeriod.DAY): (PriceUnit.GIB_HOUR, Decimal(24)),
        (CloudRuTariffUnit.GB, CloudRuTariffPeriod.MONTH): (PriceUnit.GIB_MONTH, Decimal(1)),
        (CloudRuTariffUnit.GB, CloudRuTariffPeriod.ONCE): (PriceUnit.GIB, Decimal(1)),
        (CloudRuTariffUnit.TB, CloudRuTariffPeriod.HOUR): (PriceUnit.GIB_HOUR, Decimal(1024)),
        (CloudRuTariffUnit.TB, CloudRuTariffPeriod.MONTH): (PriceUnit.GIB_MONTH, Decimal(1024)),
        (CloudRuTariffUnit.TB, CloudRuTariffPeriod.ONCE): (PriceUnit.GIB, Decimal(1024)),
    }
    TRAFFIC: ClassVar[re.Pattern[str]] = re.compile(r"трафик|выгрузк|download|исходящ", re.IGNORECASE)
    TRAFFIC_TIER: ClassVar[re.Pattern[str]] = re.compile(
        r"(?:\bот\s+(?P<start>\d+)(?:\s+до\s+(?P<end>\d+))?|\bдо\s+(?P<upto>\d+))\s*(?P<size>ГБ|ТБ)\b"  # noqa: RUF001
    )
    TRAFFIC_PACKAGE: ClassVar[re.Pattern[str]] = re.compile(
        r"пакет\w*\b.*?(?P<volume>\d+(?:[.,]\d+)?)\s*(?P<size>ГБ|ТБ)\b", re.IGNORECASE
    )
    TIB_GIB: ClassVar[Decimal] = Decimal(1024)
    PRICE_CURRENCY: ClassVar[str] = "RUB"
    REGION: ClassVar[str] = "ru"
    GRID_HEADER_ROWS: ClassVar[str] = '//*[@role="row"][.//*[@role="columnheader"]]'
    GRID_HEADERS: ClassVar[str] = './/*[@role="columnheader"]'
    GRID_ROWS: ClassVar[str] = './..//*[@role="row"][.//*[@role="cell"]]'
    GRID_CELLS: ClassVar[str] = './/*[@role="cell"]'
    UNIT_SEPARATOR: ClassVar[str] = " / "
    SERVICE_META: ClassVar[str] = "price_service"
    VAT_ATTRIBUTE: ClassVar[str] = "vat"
    VAT_EXCLUDED: ClassVar[str] = "excluded"

    PRODUCT_PAGE_PRICES: ClassVar[bool] = True
    PAGE_TEXT_PRICES: ClassVar[bool] = True
    name = "cloudru"
    catalogue_url: ClassVar[str] = "https://cloud.ru/products"

    def __init__(self, crawldir: Optional[Union[str, Path]] = None, interval: float = 300.0) -> None:
        """Initialize the crawler.

        Args:
            crawldir (Optional[Union[str, Path]]): Directory for checkpoint files, enabling pause/resume.
            interval (float): Seconds between periodic checkpoint saves.
        """
        super().__init__(crawldir=crawldir, interval=interval)
        self.flight = NextFlightData(self.name)

    ############################
    # Internal Helpers Methods #
    ############################

    def _catalogue(self, response: Response) -> List[JsonValue]:
        """Read the products of the catalogue held by the flight data of the page.

        Args:
            response (Response): The catalogue page.

        Returns:
            List[JsonValue]: The raw products, in the order of the catalogue.

        Raises:
            CatalogueFormatError: If the flight data holds no catalogue.
        """
        catalogue = self.flight.find(
            self.flight.documents(response), CloudRuProductField.PRODUCTS, CloudRuProductField.CATEGORIES
        )
        if catalogue is None:
            self.logger.error("The %s page %s holds no products catalogue.", self.name, response.url)
            raise CatalogueFormatError(self.name, response.url, "the flight data holds no products catalogue")
        products = catalogue.get(CloudRuProductField.PRODUCTS)
        listed = products if isinstance(products, list) else []
        self.logger.debug("%d products in the %s catalogue of %s.", len(listed), self.name, response.url)
        return listed

    def _categories(self, product: Dict[str, JsonValue]) -> List[str]:
        """Read the catalogue tabs a product is filed under, without the selections.

        Args:
            product (Dict[str, JsonValue]): The raw product.

        Returns:
            List[str]: The category labels, as written on the website, in order.
        """
        categories = product.get(CloudRuProductField.CATEGORIES)
        labels: List[str] = []
        for category in categories if isinstance(categories, list) else []:
            fields = self._as_object(category)
            if self._as_text(fields.get(CloudRuProductField.SLUG)) in self.MARKETING_CATEGORIES:
                continue
            if label := self._as_text(fields.get(CloudRuProductField.TITLE)):
                labels.append(label)
        return labels

    def _product_url(self, product: Dict[str, JsonValue]) -> Optional[str]:
        """Get the absolute page URL of a product.

        Args:
            product (Dict[str, JsonValue]): The raw product.

        Returns:
            Optional[str]: Its custom link, else its `/products/<slug>` page, `None` without either.
        """
        link = (self._as_text(product.get(CloudRuProductField.CUSTOM_LINK)) or "").strip()
        slug = (self._as_text(product.get(CloudRuProductField.SLUG)) or "").strip()
        if not link and slug:
            link = self.PRODUCT_PATH.format(slug=slug)
        return urljoin(self.SITE_URL, link) if link else None

    def _product(self, value: JsonValue) -> Optional[CloudProduct]:
        """Build the product of a catalogue entry.

        Args:
            value (JsonValue): The raw product.

        Returns:
            Optional[CloudProduct]: The product, `None` for an unavailable or invalid entry (logged).
        """
        product = self._as_object(value)
        name = self._as_text(product.get(CloudRuProductField.TITLE))
        if product.get(CloudRuProductField.AVAILABLE) is False:
            self.logger.debug("Skipping the %s product %r, marked unavailable.", self.name, name)
            return None
        return self._build_product(
            name,
            self._as_text(product.get(CloudRuProductField.DESCRIPTION)),
            self._product_url(product),
            categories=self._categories(product),
        )

    def _documents(self, response: Response) -> Dict[str, str]:
        """Read the tariff documents listed by the navigation of a tariffs page.

        Args:
            response (Response): The tariffs page.

        Returns:
            Dict[str, str]: The service of each document (its title between guillemets), by URL.

        Raises:
            CatalogueFormatError: If the navigation lists no tariff document.
        """
        documents: Dict[str, str] = {}
        for entry in self.flight.objects(self.flight.documents(response)):
            href, title = entry.get(CloudRuTariffField.HREF), entry.get(CloudRuTariffField.TITLE)
            if not isinstance(href, str) or not href.startswith("/tariffs/") or not isinstance(title, str):
                continue
            if self.SKIPPED_PATHS.search(href):
                continue
            named = self.SERVICE_TITLE.search(title)
            documents.setdefault(f"{self.DOCUMENTS_URL}{href}", named.group("service") if named else title)
        if not documents:
            self.logger.error("The %s tariffs page %s lists no tariff document.", self.name, response.url)
            raise CatalogueFormatError(self.name, response.url, "the tariffs navigation lists no document")
        return documents

    def _effective(self, response: Response) -> Optional[date]:
        """Read the date a tariff document takes effect.

        Args:
            response (Response): The document page.

        Returns:
            Optional[date]: The date, None when not stated.
        """
        match = self.EFFECTIVE.search(response.body.decode("utf-8", errors="replace"))
        month = self.MONTHS.get(match.group("month")) if match else None
        if match is None or month is None:
            self.logger.debug("The %s tariff document %s states no effective date.", self.name, response.url)
            return None
        return date(int(match.group("year")), month, int(match.group("day")))

    def _decimal(self, value: JsonValue) -> Optional[Decimal]:
        """Read a price written with a decimal comma.

        Args:
            value (JsonValue): The cell.

        Returns:
            Optional[Decimal]: The price, None when not a number.
        """
        text = re.sub(r"\s", "", str(value or "")).replace(",", ".")
        return Decimal(text) if re.fullmatch(r"\d+(?:\.\d+)?", text) else None

    def _gib(self, amount: str, size: str) -> Decimal:
        """Convert a volume written in GB or TB into GiB.

        Args:
            amount (str): The volume, e.g. `100`, `2,5`.
            size (str): Its unit as written (`ГБ`, `ТБ`).

        Returns:
            Decimal: The volume, in GiB.
        """
        self.logger.debug("Convert the %s volume %s %s into GiB.", self.name, amount, size)
        volume = Decimal(amount.replace(",", "."))
        return volume * self.TIB_GIB if size == CloudRuTariffUnit.TB else volume

    def _tariff_unit(self, unit_raw: str) -> Optional[CloudRuTariffUnit]:
        """Name the unit of a tariff row, whatever its case or final dot (`Гб`, `ГБ.`, `шт`).

        Args:
            unit_raw (str): The unit as written.

        Returns:
            Optional[CloudRuTariffUnit]: The unit, None for one not mapped (e.g. `млн шт`).
        """
        self.logger.debug("Name the %s tariff unit %r.", self.name, unit_raw)
        written = unit_raw.strip().rstrip(".").casefold()
        return next((unit for unit in CloudRuTariffUnit if unit.rstrip(".").casefold() == written), None)

    def _traffic_fields(self, name: str, unit: Optional[CloudRuTariffUnit]) -> Dict[str, RawValue]:
        """Read what a traffic row changes in its price: per GiB sent, its volume tier, or its prepaid volume.

        Args:
            name (str): The name of the row.
            unit (Optional[CloudRuTariffUnit]): Its unit (`ГБ`, `ТБ`, `шт.`), None when not mapped.

        Returns:
            Dict[str, RawValue]: The fields replacing those of its unit and period, none for a row pricing no volume
                sent (a stored volume, a piece).

        Notes:
            The tariffs price a volume sent per GB "per month" (the month it is billed in): it is a price per GiB
            sent, not stored. A prepaid traffic package (`Покупка пакета исходящего трафика 100 ТБ`) is priced
            whole: one package is its volume in GiB, a commitment.
        """
        self.logger.debug("Read whether the %s tariff row %r prices a volume sent.", self.name, name[:80])
        if unit not in (CloudRuTariffUnit.GB, CloudRuTariffUnit.TB) or not self.TRAFFIC.search(name):
            return {}
        package = self.TRAFFIC_PACKAGE.search(name)
        if package is not None:
            return {
                "unit": PriceUnit.GIB,
                "unit_factor": self._gib(package.group("volume"), package.group("size")),
                "model": PriceModel.COMMITMENT,
            }
        fields: Dict[str, RawValue] = {
            "unit": PriceUnit.GIB,
            "unit_factor": self.TIB_GIB if unit == CloudRuTariffUnit.TB else Decimal(1),
        }
        tier = self.TRAFFIC_TIER.search(name)
        if tier is not None:
            end = tier.group("end") or tier.group("upto")
            fields["tier_start"] = self._gib(tier.group("start") or "0", tier.group("size"))
            fields["tier_end"] = self._gib(end, tier.group("size")) if end else None
        return fields

    def _row_price(
        self, row: Dict[str, str], service: str, url: str, effective: Optional[date]
    ) -> Optional[ServicePrice]:
        """Read the price of a tariff table row.

        Args:
            row (Dict[str, str]): The row, by column header start (`CloudRuTariffColumn`).
            service (str): The service of its document.
            url (str): Its document.
            effective (Optional[date]): The date the document takes effect.

        Returns:
            Optional[ServicePrice]: The price without VAT, None without price.
        """
        name = row.get(CloudRuTariffColumn.NAME, "")
        price = self._decimal(row.get(CloudRuTariffColumn.PRICE_WITHOUT_VAT))
        with_vat = self._decimal(row.get(CloudRuTariffColumn.PRICE_WITH_VAT))
        if not name or (price is None and with_vat is None):
            self.logger.debug("The tariff row %r has no name or price, skipping it.", name)
            return None
        unit_raw, period_raw = row.get(CloudRuTariffColumn.UNIT, ""), row.get(CloudRuTariffColumn.PERIOD, "")
        tariff_unit = self._tariff_unit(unit_raw)
        unit, factor = (
            self.UNITS.get((tariff_unit, CloudRuTariffPeriod(period_raw)), (PriceUnit.OTHER, Decimal(1)))
            if tariff_unit is not None and period_raw in CloudRuTariffPeriod
            else (PriceUnit.OTHER, Decimal(1))
        )
        attributes: Dict[str, JsonValue] = {self.VAT_ATTRIBUTE: self.VAT_EXCLUDED if price is not None else "included"}
        if price is not None and with_vat is not None:
            attributes["price_with_vat"] = str(with_vat)
        amount = price if price is not None else with_vat
        fields: Dict[str, RawValue] = {
            "sku_key": f"{url.removeprefix(self.DOCUMENTS_URL)}/{name}/{unit_raw}/{period_raw}",
            "service": service,
            "family": url.removeprefix(f"{self.DOCUMENTS_URL}/tariffs/").split("/")[0],
            "region": self.REGION,
            "attributes": attributes,
            "unit": unit,
            "unit_raw": f"{unit_raw}/{period_raw}".strip("/") or None,
            "unit_factor": factor,
            "price": amount,
            "currency": self.PRICE_CURRENCY,
            "model": PriceModel.FREE if amount == 0 else PriceModel.ON_DEMAND,
            "term": PriceTerm.NONE,
            "effective_from": effective,
            "source_url": url,
            "source_kind": PriceSourceKind.DOCUMENT,
        }
        traffic = self._traffic_fields(name, tariff_unit)
        if amount == 0:
            traffic.pop("model", None)
        fields.update(traffic)
        instance = self.INSTANCE.search(name)
        if instance is not None and unit == PriceUnit.UNIT_HOUR:
            flavor = self.FLAVOR.search(name)
            fields.update(
                {
                    "unit": PriceUnit.HOUR,
                    "instance_type": flavor.group("flavor")
                    if flavor
                    else name
                    if len(name) <= self.NAME_LIMIT
                    else None,
                    "vcpu": int(instance.group("cpu")),
                    "memory_gib": Decimal(instance.group("ram").replace(",", ".")),
                }
            )
        return self._price_fact(fields)

    def _column(self, header: str) -> Optional[CloudRuTariffColumn]:
        """Name the column of a tariff table header.

        Args:
            header (str): The header, e.g. the price without VAT (`PRICE_WITHOUT_VAT`) followed by its currency.

        Returns:
            Optional[CloudRuTariffColumn]: The column it starts with, None for a column not read (e.g. the VAT).
        """
        self.logger.debug("Name the %s tariff column %r.", self.name, header)
        return next((column for column in CloudRuTariffColumn if header.startswith(column)), None)

    def _grid_cells(self, columns: List[Optional[CloudRuTariffColumn]], cells: List[str]) -> Dict[str, str]:
        """Read the cells of a grid row by their column, the unit and period column split in two.

        Args:
            columns (List[Optional[CloudRuTariffColumn]]): The column of each header, in order.
            cells (List[str]): The cell texts of the row, in the same order.

        Returns:
            Dict[str, str]: The row, by column header start (`CloudRuTariffColumn`), the other columns left out.
        """
        self.logger.debug("Read a %s grid row of %d cells.", self.name, len(cells))
        row: Dict[str, str] = {}
        for column, text in zip(columns, cells, strict=False):
            if column == CloudRuTariffColumn.UNIT_PERIOD:
                unit, _, period = text.rpartition(self.UNIT_SEPARATOR)
                row[CloudRuTariffColumn.UNIT] = unit if period else text
                row[CloudRuTariffColumn.PERIOD] = period if unit else ""
            elif column is not None:
                row[column] = text
        return row

    def _grid_tables(self, response: Response) -> List[Dict[str, str]]:
        """Read the rows of the HTML price grids of a tariff document, each under its own headers.

        Args:
            response (Response): The document page.

        Returns:
            List[Dict[str, str]]: Each row, by column header start (`CloudRuTariffColumn`), the other columns left
            out, none when the page draws no grid.
        """
        rows: List[Dict[str, str]] = []
        grids = response.xpath(self.GRID_HEADER_ROWS)
        for header in grids:
            columns = [
                self._column(self._clean_text(cell.get_all_text(separator=" ", strip=True)))
                for cell in header.xpath(self.GRID_HEADERS)
            ]
            for line in header.xpath(self.GRID_ROWS):
                cells = [
                    self._clean_text(cell.get_all_text(separator=" ", strip=True))
                    for cell in line.xpath(self.GRID_CELLS)
                ]
                rows.append(self._grid_cells(columns, cells))
        self.logger.debug(
            "%d price grids, %d rows in the %s tariff document %s.", len(grids), len(rows), self.name, response.url
        )
        return rows

    def _tables(self, response: Response) -> Iterator[Dict[str, str]]:
        """Read the rows of the price tables of a tariff document: its HTML grids, else its flight data tables.

        Args:
            response (Response): The document page.

        Yields:
            Dict[str, str]: Each row, by column header start (`CloudRuTariffColumn`), the other columns left out.
        """
        grid = self._grid_tables(response)
        if grid:
            yield from grid
            return
        tables = 0
        for table in self.flight.objects(self.flight.documents(response)):
            definitions, data = table.get(CloudRuTariffField.COLUMN_DEFINITIONS), table.get(CloudRuTariffField.DATA)
            if not isinstance(definitions, list) or not isinstance(data, list):
                continue
            tables += 1
            keys: Dict[str, CloudRuTariffColumn] = {}
            for definition in definitions:
                header = definition.get(CloudRuTariffField.HEADER) if isinstance(definition, dict) else None
                key = definition.get(CloudRuTariffField.ACCESSOR_KEY) if isinstance(definition, dict) else None
                column = self._column(str(header))
                if column is not None and isinstance(key, str):
                    keys[key] = column
            if not keys:
                self.logger.debug(
                    "A %s table of %s has no known price column, its rows are empty.", self.name, response.url
                )
            for row in data:
                if isinstance(row, dict):
                    yield {column.value: self._clean_text(str(row.get(key) or "")) for key, column in keys.items()}
        self.logger.debug("%d price tables in the %s tariff document %s.", tables, self.name, response.url)

    def _free_quotas(self, response: Response) -> Iterator[FreeTier]:
        """Read the quotas of the standard package of the free tier rules: one always-free row per quota.

        Args:
            response (Response): The free tier rules.

        Yields:
            FreeTier: Each quota of each service.
        """
        count = 0
        seen: Dict[str, int] = {}
        for item in response.xpath(self.FREE_SERVICES):
            name = item.css(self.FREE_SERVICE_NAME).first
            service = self._page_text(name).rstrip(":") if name is not None else ""
            if not service:
                continue
            monthly = bool(self.FREE_MONTHLY.search(self._page_text(item)))
            for quota in item.xpath(self.FREE_QUOTAS):
                text = self._page_text(quota).rstrip(";.")
                offer = self._free_offer(
                    {
                        "free_key": self._free_key(seen, service, text),
                        "service": service,
                        "kind": FreeTierKind.ALWAYS_FREE,
                        "period": "month" if monthly else None,
                        "source_url": self.FREE_URL,
                        "source_kind": PriceSourceKind.DOCUMENT,
                    },
                    text,
                )
                if offer is not None:
                    count += 1
                    yield offer
        if not count:
            self.logger.warning("The %s free tier rules %s state no quota: not recorded.", self.name, response.url)
            return
        self._record_price_source(self.FREE_URL, count)
        self.logger.info("The %s free tier rules are read: %d quotas.", self.name, count)

    async def _price_requests(self) -> AsyncGenerator[Request]:
        """Request the tariffs home page, whose navigation lists the tariff documents, then the free tier rules.

        Yields:
            Request: Their requests.
        """
        self.logger.info("Reading the %s tariff documents from %s.", self.name, self.TARIFFS_URL)
        yield self._price_request(self.TARIFFS_URL)
        self.logger.info("Reading the %s free tier rules from %s.", self.name, self.FREE_URL)
        yield self._price_request(self.FREE_URL, {self.FREE_META: True})

    async def _extract_prices(self, response: Response) -> AsyncGenerator[PriceFact]:
        """Read the tariffs home page, or a tariff document.

        Args:
            response (Response): The page.

        Yields:
            PriceFact: The requests of the tariff documents, or the prices of a document.

        Raises:
            CatalogueFormatError: If the page holds no flight data, or the navigation lists no document.

        Notes:
            The free tier rules (`FREE_META`) are read by `_free_quotas` instead.
        """
        if response.meta.get(self.FREE_META):
            for offer in self._free_quotas(response):
                yield offer
            return
        service = response.meta.get(self.SERVICE_META)
        if not isinstance(service, str):
            documents = self._documents(response)
            self.logger.info("%d %s tariff documents to read.", len(documents), self.name)
            for url, title in documents.items():
                yield self._price_request(url, {self.SERVICE_META: title})
            return
        url = str(response.url).split("?")[0]
        effective = self._effective(response)
        found = 0
        seen: Dict[str, int] = {}
        for row in self._tables(response):
            fact = self._row_price(row, service, url, effective)
            if fact is None:
                continue
            count = seen.get(fact.sku_key, 0)
            seen[fact.sku_key] = count + 1
            found += 1
            yield fact if not count else fact.model_copy(update={"sku_key": f"{fact.sku_key}#{count}"})
        self._record_price_source(url, found)
        self.logger.debug("The %s tariff document %s gave %d prices.", self.name, url, found)

    ############################
    # Publicly Exposed Methods #
    ############################

    def extract_products(self, response: Response) -> Iterator[CloudProduct]:
        """Extract the products of the catalogue, filed under their catalogue tabs.

        Args:
            response (Response): The catalogue page.

        Yields:
            Iterator[CloudProduct]: Each valid product, once, with the categories of all its entries.
        """
        products = [product for product in map(self._product, self._catalogue(response)) if product]
        self.logger.debug("%d valid products in the %s catalogue of %s.", len(products), self.name, response.url)
        yield from self._merge_categories(products)
