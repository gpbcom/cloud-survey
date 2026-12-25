from __future__ import annotations

# Standard Library Imports.
import re
from decimal import Decimal
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional

# First Party Imports.
from crawler.cloud.civo.enums import CivoPriceOption
from models.cloud.enums import PriceModel, PriceSourceKind, PriceTerm, PriceUnit
from models.cloud.prices.price_field_check import RawValue


class CivoPriceFields:
    """Builder of the raw fields of the prices of the Civo pricing page, whatever its markup.

    Attributes:
        TERMS (ClassVar[Dict[str, PriceTerm]]): The term of a commitment, by its months.
        PER_GIB (ClassVar[re.Pattern[str]]): A row priced per GB (a storage).
        SIZE (ClassVar[re.Pattern[str]]): A memory or storage size, in GB or TB.
        COUNT (ClassVar[re.Pattern[str]]): The count a cell starts with (cores).
        TB (ClassVar[str]): The terabyte unit of a size.
        GIB_PER_TB (ClassVar[Decimal]): The GiB of a TB.
        FREE (ClassVar[str]): The word of a free row (case-folded).
        TRAFFIC_UNIT (ClassVar[str]): The unit written for a free traffic row.
        ON_DEMAND (ClassVar[str]): The key part of an on-demand price.
        HEADING_ATTRIBUTE (ClassVar[str]): The attribute holding the heading of a table.
        ROW_ATTRIBUTE (ClassVar[str]): The attribute holding the plain cells of a row.
        currency (str): The currency of the pricing page.
        source_url (str): The pricing page.
        logger (Logger): The builder logger, the crawler one.

    Notes:
        A row is told apart by its cells which are not prices (`plain`), joined by ` | `, in its group (the id of its
        former table, e.g. `nvidia-a100-80gb`): its price keys are `<group>/<plain>/<hourly|monthly>/<term>`, the
        term being `on-demand` or the months of a commitment (`6` to `36`), and a free row's key is `<group>/<name>`.
        The service is the section of the group, title-cased (`nvidia-gpus` gives `Nvidia Gpus`). Both markups of
        the page (the former HTML tables, the pricing data of the current page) give the same fields, so the stored
        history goes on across the markup change.
    """

    TERMS: ClassVar[Dict[str, PriceTerm]] = {
        "6": PriceTerm.SIX_MONTHS,
        "12": PriceTerm.ONE_YEAR,
        "24": PriceTerm.TWO_YEARS,
        "36": PriceTerm.THREE_YEARS,
    }
    PER_GIB: ClassVar[re.Pattern[str]] = re.compile(r"^Per (?:1 )?GB$", re.IGNORECASE)
    SIZE: ClassVar[re.Pattern[str]] = re.compile(r"([\d.]+)\s*(GB|TB)\b", re.IGNORECASE)
    COUNT: ClassVar[re.Pattern[str]] = re.compile(r"^(\d+)")
    TB: ClassVar[str] = "TB"
    GIB_PER_TB: ClassVar[Decimal] = Decimal(1024)
    FREE: ClassVar[str] = "free"
    TRAFFIC_UNIT: ClassVar[str] = "GB"
    ON_DEMAND: ClassVar[str] = "on-demand"
    HEADING_ATTRIBUTE: ClassVar[str] = "heading"
    ROW_ATTRIBUTE: ClassVar[str] = "row"

    def __init__(self, currency: str, source_url: str, logger: Optional[Logger] = None) -> None:
        """Initialize the builder.

        Args:
            currency (str): The currency of the pricing page.
            source_url (str): The pricing page.
            logger (Optional[Logger]): The crawler logger, a module logger by default.
        """
        self.currency = currency
        self.source_url = source_url
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Internal Helpers Methods #
    ############################

    def _size_gib(self, text: str) -> Optional[Decimal]:
        """Read a memory or storage size in GiB, e.g. `96 GB`, `2.5TB`, `200GB NVMe`.

        Args:
            text (str): The size.

        Returns:
            Optional[Decimal]: The size, `None` when unreadable.
        """
        match = self.SIZE.search(text)
        if match is None:
            return None
        return Decimal(match[1]) * (self.GIB_PER_TB if match[2].upper() == self.TB else 1)

    def _name(self, group: str, plain: List[str]) -> str:
        """Name a row: its first plain cell, else its group.

        Args:
            group (str): The group of the row.
            plain (List[str]): The cells of the row which are not prices.

        Returns:
            str: The name of the row.
        """
        return plain[0] if plain else group

    ############################
    # Publicly Exposed Methods #
    ############################

    def is_per_gib(self, name: str) -> bool:
        """Tell whether a row is priced per GiB (a storage), from its name.

        Args:
            name (str): The name of the row, e.g. `Per 1 GB`.

        Returns:
            bool: Whether the row is priced per GiB.
        """
        return self.PER_GIB.search(name) is not None

    def is_free(self, text: str) -> bool:
        """Tell whether a price text states a free row.

        Args:
            text (str): The price text, e.g. `Free`.

        Returns:
            bool: Whether it is the free word.
        """
        return text.casefold() == self.FREE

    def specs(self, cpu: str = "", ram: str = "", storage: str = "") -> Dict[str, RawValue]:
        """Read the hardware of a row.

        Args:
            cpu (str): Its cores or vCPUs, e.g. `8 cores`, `12`.
            ram (str): Its memory, e.g. `96 GB`.
            storage (str): Its storage, e.g. `200GB NVMe`, `Per 1 GB`.

        Returns:
            Dict[str, RawValue]: Its `vcpu`, `memory_gib` and `storage_gib`, those stated.
        """
        specs: Dict[str, RawValue] = {}
        if count := self.COUNT.match(cpu):
            specs["vcpu"] = int(count[1])
        if (memory := self._size_gib(ram)) is not None:
            specs["memory_gib"] = memory
        if (size := self._size_gib(storage)) is not None:
            specs["storage_gib"] = size
        return specs

    def row(
        self, section: str, group: str, plain: List[str], heading: str, specs: Dict[str, RawValue]
    ) -> Dict[str, RawValue]:
        """Build the fields shared by the prices of a row.

        Args:
            section (str): The section of the row, e.g. `nvidia-gpus`.
            group (str): The group of the row, e.g. `nvidia-a100-80gb`.
            plain (List[str]): The cells of the row which are not prices (its identity).
            heading (str): The heading of its table.
            specs (Dict[str, RawValue]): Its hardware (`specs`).

        Returns:
            Dict[str, RawValue]: The service, family, instance type, attributes, currency and source of its prices.
        """
        name = self._name(group, plain)
        return {
            "service": section.replace("-", " ").title(),
            "family": group,
            "instance_type": name if not self.is_per_gib(name) else None,
            "attributes": {self.HEADING_ATTRIBUTE: heading, self.ROW_ATTRIBUTE: " | ".join(plain)},
            "currency": self.currency,
            "source_url": self.source_url,
            "source_kind": PriceSourceKind.PAGE,
            **specs,
        }

    def price(
        self,
        row: Dict[str, RawValue],
        group: str,
        plain: List[str],
        option: CivoPriceOption,
        amount: Decimal,
        term: Optional[str],
    ) -> Dict[str, RawValue]:
        """Build the fields of one price of a row: hourly or monthly, on demand or for a commitment term.

        Args:
            row (Dict[str, RawValue]): The fields of the row (`row`).
            group (str): The group of the row.
            plain (List[str]): The cells of the row which are not prices.
            option (CivoPriceOption): Whether the price is hourly or monthly.
            amount (Decimal): The price.
            term (Optional[str]): The months of its commitment, `None` on demand.

        Returns:
            Dict[str, RawValue]: The fields of the price, per GiB for a storage row.
        """
        hourly = option is CivoPriceOption.HOURLY
        per_gib = self.is_per_gib(self._name(group, plain))
        unit = (
            (PriceUnit.GIB_HOUR if hourly else PriceUnit.GIB_MONTH)
            if per_gib
            else PriceUnit.HOUR
            if hourly
            else PriceUnit.MONTH
        )
        return {
            **row,
            "sku_key": f"{group}/{' | '.join(plain)}/{option.value}/{term or self.ON_DEMAND}",
            "unit": unit,
            "unit_raw": option.value,
            "price": amount,
            "model": PriceModel.FREE if amount == 0 else PriceModel.COMMITMENT if term else PriceModel.ON_DEMAND,
            "term": self.TERMS.get(term or "", PriceTerm.NONE),
        }

    def free(self, row: Dict[str, RawValue], group: str, name: str) -> Dict[str, RawValue]:
        """Build the fields of a free row (the data transfer).

        Args:
            row (Dict[str, RawValue]): The fields of the row (`row`).
            group (str): The group of the row.
            name (str): The name of the row, e.g. `Egress`.

        Returns:
            Dict[str, RawValue]: The fields of the free price, per GiB of traffic.
        """
        self.logger.debug("The Civo row %s/%s is free.", group, name)
        return {
            **row,
            "sku_key": f"{group}/{name}",
            "unit": PriceUnit.GIB,
            "unit_raw": self.TRAFFIC_UNIT,
            "price": Decimal(0),
            "model": PriceModel.FREE,
        }
