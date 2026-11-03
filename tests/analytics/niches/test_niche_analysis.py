from __future__ import annotations

import asyncio
import math
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import List, Optional
from unittest.mock import AsyncMock, MagicMock

import pytest

from analytics.niches.config_loader import NicheConfigLoader
from analytics.niches.data.niche_loader import NicheLoader
from analytics.niches.exception import NicheFileError
from analytics.niches.help_loader import NicheHelpLoader
from analytics.niches.niche_analysis import NicheAnalysis
from models.cloud.enums import CloudProvider, DateSource
from models.niches.config.niche_config import NicheConfig
from models.niches.data.niche_data import NicheData
from models.niches.data.niche_product import NicheProduct
from models.niches.enums import NicheCard, NicheColumn, NicheControl, NicheFinding
from models.niches.niche_query import NicheQuery


def products(
    provider: CloudProvider, year: int, domains: List[str], deleted: Optional[int] = None
) -> List[NicheProduct]:
    return [NicheProduct(provider=provider, year=year, deleted=deleted, domains=[domain]) for domain in domains]


@pytest.fixture
def config() -> NicheConfig:
    return NicheConfig(min_products=2, first_year=2020, leaders=[CloudProvider.AWS, CloudProvider.AZURE])


@pytest.fixture
def data() -> NicheData:
    return NicheData(
        products=[
            *products(CloudProvider.AWS, 2020, ["compute", "compute", "storage", "storage"]),
            *products(CloudProvider.AZURE, 2020, ["compute", "compute", "compute", "storage"]),
            *products(CloudProvider.GCP, 2021, ["network", "network"]),
            NicheProduct(provider=CloudProvider.GCP, year=None, domains=["compute"]),
        ],
        domains=["compute", "network", "storage"],
    )


def test_the_breadth_is_the_inverse_of_the_sum_of_squared_shares(config: NicheConfig, data: NicheData) -> None:
    report = NicheAnalysis(config).run(NicheQuery(), data)

    aws, azure = report.breadth(CloudProvider.AWS, 2020), report.breadth(CloudProvider.AZURE, 2020)
    assert aws is not None
    assert azure is not None
    assert aws.breadth == pytest.approx(2.0)
    assert aws.standardized == pytest.approx(0.5)
    assert azure.breadth == pytest.approx(1 / (0.75**2 + 0.25**2))
    assert aws.occupied == 2


def test_the_overlap_is_asymmetric_and_pianka_symmetric(config: NicheConfig, data: NicheData) -> None:
    report = NicheAnalysis(config).run(NicheQuery(), data)

    aws_azure = report.overlap(CloudProvider.AWS, CloudProvider.AZURE, 2020)
    azure_aws = report.overlap(CloudProvider.AZURE, CloudProvider.AWS, 2020)
    assert aws_azure is not None
    assert azure_aws is not None
    shared = 0.5 * 0.75 + 0.5 * 0.25
    assert aws_azure.alpha == pytest.approx(shared / 0.5)
    assert azure_aws.alpha == pytest.approx(shared / 0.625)
    assert aws_azure.pianka == pytest.approx(azure_aws.pianka)
    assert aws_azure.pianka == pytest.approx(shared / math.sqrt(0.5 * 0.625))


def test_a_provider_below_the_threshold_or_undated_is_not_compared(config: NicheConfig, data: NicheData) -> None:
    report = NicheAnalysis(config).run(NicheQuery(), data)

    assert report.breadth(CloudProvider.GCP, 2020) is None
    assert report.breadth(CloudProvider.GCP, 2021) is not None
    assert next(row for row in report.coverage if row.provider is CloudProvider.GCP).dated == 2


def test_a_deleted_product_leaves_the_niche_from_its_deletion(config: NicheConfig) -> None:
    data = NicheData(
        products=[
            *products(CloudProvider.AWS, 2020, ["compute", "storage"]),
            *products(CloudProvider.AWS, 2020, ["network"], deleted=2021),
            *products(CloudProvider.AZURE, 2020, ["compute", "storage"]),
        ],
        domains=["compute", "network", "storage"],
    )

    report = NicheAnalysis(config).run(NicheQuery(), data)

    first, second = report.breadth(CloudProvider.AWS, 2020), report.breadth(CloudProvider.AWS, 2021)
    assert first is not None
    assert second is not None
    assert (first.occupied, second.occupied) == (3, 2)


def test_the_market_summary_averages_the_leaders(config: NicheConfig, data: NicheData) -> None:
    report = NicheAnalysis(config).run(NicheQuery(), data)

    first = report.market[0]
    assert (first.year, first.providers) == (2020, 2)
    shared = 0.5 * 0.75 + 0.5 * 0.25
    expected = (shared / 0.5 + shared / 0.625) / 2
    assert first.leaders == pytest.approx(expected)
    assert first.median == pytest.approx(expected)


def test_the_query_restricts_the_providers(config: NicheConfig, data: NicheData) -> None:
    report = NicheAnalysis(config).run(NicheQuery(providers=[CloudProvider.AWS, CloudProvider.GCP]), data)

    assert {row.provider for row in report.breadths} == {CloudProvider.AWS, CloudProvider.GCP}


def test_without_dated_products_nothing_is_measured(config: NicheConfig) -> None:
    report = NicheAnalysis(config).run(NicheQuery(), NicheData())

    assert report.breadths == []
    assert report.market == []


def test_the_loader_keeps_website_dates_and_drops_excluded_domains() -> None:
    launched = datetime(2019, 5, 1, tzinfo=UTC)
    items = [
        SimpleNamespace(
            service_domains=["compute", "other"], added_from=DateSource.WEBSITE, added_at=launched, deleted_at=None
        ),
        SimpleNamespace(service_domains=["storage"], added_from=DateSource.CRAWL, added_at=launched, deleted_at=None),
        SimpleNamespace(service_domains=["other"], added_from=DateSource.WEBSITE, added_at=launched, deleted_at=None),
    ]
    storage = MagicMock()
    storage.catalogues.items = AsyncMock(
        side_effect=lambda provider: (None, items) if provider is CloudProvider.AWS else None
    )

    data = asyncio.run(NicheLoader(NicheConfig(excluded_domains=["other"])).load(storage))

    assert [(product.year, product.domains) for product in data.products] == [(2019, ["compute"]), (None, ["storage"])]
    assert data.domains == ["compute", "storage"]


def test_the_repository_configuration_loads() -> None:
    config = NicheConfigLoader().load()

    assert config.min_products >= 2
    assert config.pairs
    assert config.doc_years


def test_an_invalid_configuration_is_reported(tmp_path) -> None:
    path = tmp_path / "niches.yaml"
    path.write_text("min_products: 1\n", encoding="utf-8")

    with pytest.raises(NicheFileError):
        NicheConfigLoader().load(path)


@pytest.mark.parametrize(
    ("group", "values"),
    [
        ("controls", list(NicheControl)),
        ("columns", list(NicheColumn)),
        ("cards", list(NicheCard)),
        ("overview", list(NicheFinding)),
    ],
)
def test_every_control_column_and_card_is_explained(group: str, values: List[str]) -> None:
    help_texts = NicheHelpLoader().load()

    assert [value for value in values if help_texts.entry(group, str(value)) is None] == []
