from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import List, Optional
from unittest.mock import AsyncMock, MagicMock

import pytest

from analytics.ecosystems.config_loader import EcosystemConfigLoader
from analytics.ecosystems.data.ecosystem_loader import EcosystemLoader
from analytics.ecosystems.ecosystem_analysis import EcosystemAnalysis
from analytics.ecosystems.exception import EcosystemFileError
from analytics.ecosystems.help_loader import EcosystemHelpLoader
from analytics.ecosystems.measures.publisher_names import PublisherNames
from models.cloud.enums import CloudProvider, DateSource
from models.ecosystems.config.ecosystem_config import EcosystemConfig
from models.ecosystems.data.ecosystem_data import EcosystemData
from models.ecosystems.data.marketplace_listing import MarketplaceListing
from models.ecosystems.data.platform_product import PlatformProduct
from models.ecosystems.ecosystem_query import EcosystemQuery
from models.ecosystems.enums import EcosystemCard, EcosystemColumn, EcosystemControl, EcosystemFinding, Precedence

AWS, AZURE, GCP = CloudProvider.AWS, CloudProvider.AZURE, CloudProvider.GCP


def listing(
    provider: CloudProvider, publisher: str, year: Optional[int], categories: List[str], deleted: Optional[int] = None
) -> MarketplaceListing:
    return MarketplaceListing(provider=provider, publisher=publisher, year=year, deleted=deleted, categories=categories)


def product(year: Optional[int], categories: List[str]) -> PlatformProduct:
    return PlatformProduct(provider=AWS, year=year, categories=categories)


@pytest.fixture
def config() -> EcosystemConfig:
    return EcosystemConfig.model_validate(
        {
            "min_publishers": 2,
            "first_year": 2020,
            "legal_suffixes": ["inc", "gmbh", "ltd"],
            "own_publishers": {"amazon-web-services": ["amazon web services"]},
            "leaders": ["amazon-web-services", "microsoft-azure"],
            "platforms": ["amazon-web-services"],
            "pairs": [{"provider": "amazon-web-services", "rival": "microsoft-azure"}],
        }
    )


@pytest.fixture
def shared() -> EcosystemData:
    return EcosystemData(
        listings=[
            listing(AWS, "Acme, Inc.", 2020, ["database"]),
            listing(AWS, "Beta GmbH", 2020, ["analytics"]),
            listing(AWS, "Gamma Ltd", 2021, ["ai-ml"]),
            listing(AWS, "Amazon Web Services", 2019, ["storage"]),
            listing(AWS, "Delta", None, ["database"]),
            listing(AZURE, "ACME", 2021, ["database"]),
            listing(AZURE, "Gamma", 2020, ["ai-ml"]),
            listing(AZURE, "Zeta", 2020, ["security"]),
            listing(GCP, "acme inc", None, ["database"]),
        ]
    )


@pytest.fixture
def encroached() -> EcosystemData:
    return EcosystemData(
        listings=[
            listing(AWS, "Acme", 2020, ["database"]),
            listing(AWS, "Beta", 2020, ["analytics"]),
            listing(AWS, "Gamma", 2021, ["ai-ml"]),
            listing(AWS, "Eta", 2022, ["network"]),
            listing(AWS, "Theta", 2021, ["iot"]),
            listing(AWS, "Iota", 2021, ["queue"]),
            listing(AWS, "Amazon Web Services", 2015, ["compute"]),
        ],
        products=[
            product(2019, ["database"]),
            product(2022, ["ai-ml"]),
            product(2020, ["analytics"]),
            product(2021, ["compute"]),
            product(2021, ["network"]),
            product(None, ["queue"]),
        ],
    )


def test_publishers_are_compared_without_case_punctuation_and_legal_suffixes(config: EcosystemConfig) -> None:
    names = PublisherNames(config)

    assert names.normalize("Acme, Inc.") == names.normalize("ACME") == "acme"
    assert names.normalize("Beta Software GmbH") == "beta software"
    assert names.normalize("Inc") == "inc"
    assert names.own(AWS, names.normalize("Amazon Web Services Marketplace"))
    assert not names.own(AWS, "amazon web servicesx")
    assert not names.own(AZURE, "amazon web services")


def test_the_marketplaces_count_their_shared_publishers(config: EcosystemConfig, shared: EcosystemData) -> None:
    report = EcosystemAnalysis(config).run(EcosystemQuery(), shared)

    aws = next(row for row in report.reach if row.provider is AWS)
    gcp = next(row for row in report.reach if row.provider is GCP)
    assert (aws.listings, aws.publishers, aws.dated, aws.first_year) == (5, 5, 4, 2019)
    assert (aws.multihomed, aws.on_leaders) == (2, 2)
    assert (gcp.multihomed, gcp.on_leaders) == (1, 1)
    assert report.publishers == 6
    assert [(row.marketplaces, row.publishers) for row in report.degrees] == [(1, 4), (2, 1), (3, 1)]


def test_today_s_share_is_asymmetric(config: EcosystemConfig, shared: EcosystemData) -> None:
    report = EcosystemAnalysis(config).run(EcosystemQuery(), shared)

    aws_azure, azure_aws = report.share(AWS, AZURE), report.share(AZURE, AWS)
    assert aws_azure is not None
    assert azure_aws is not None
    assert (aws_azure.shared, aws_azure.share) == (2, pytest.approx(2 / 5))
    assert azure_aws.share == pytest.approx(2 / 3)
    assert aws_azure.jaccard == pytest.approx(azure_aws.jaccard) == pytest.approx(2 / 6)


def test_the_yearly_share_uses_the_dated_listings_once_both_have_enough(
    config: EcosystemConfig, shared: EcosystemData
) -> None:
    report = EcosystemAnalysis(config).run(EcosystemQuery(), shared)

    first, second = report.share(AWS, AZURE, 2020), report.share(AWS, AZURE, 2021)
    assert report.share(AWS, AZURE, 2019) is None
    assert first is not None
    assert second is not None
    assert (first.publishers, first.shared) == (3, 0)
    assert (second.publishers, second.shared, second.share) == (4, 2, pytest.approx(0.5))


def test_a_delisted_publisher_leaves_the_yearly_set(config: EcosystemConfig) -> None:
    data = EcosystemData(
        listings=[
            listing(AWS, "Acme", 2020, ["database"], deleted=2021),
            listing(AWS, "Beta", 2020, ["database"]),
            listing(AZURE, "Acme", 2020, ["database"]),
            listing(AZURE, "Zeta", 2020, ["database"]),
        ]
    )

    report = EcosystemAnalysis(config).run(EcosystemQuery(), data)

    first, second = report.share(AWS, AZURE, 2020), report.share(AWS, AZURE, 2021)
    assert first is not None
    assert first.shared == 1
    assert second is None


def test_each_category_gets_its_precedence(config: EcosystemConfig, encroached: EcosystemData) -> None:
    report = EcosystemAnalysis(config).run(EcosystemQuery(), encroached)

    found = {row.category: row.precedence for row in report.precedences}
    assert found == {
        "ai-ml": Precedence.PARTNERS_FIRST,
        "analytics": Precedence.SAME_YEAR,
        "compute": Precedence.PLATFORM_ONLY,
        "database": Precedence.BEFORE_DATES,
        "iot": Precedence.PARTNERS_ONLY,
        "network": Precedence.PLATFORM_FIRST,
        "queue": Precedence.UNDATED,
    }


def test_the_launches_into_partners_categories_are_read_against_the_held_share(
    config: EcosystemConfig, encroached: EcosystemData
) -> None:
    report = EcosystemAnalysis(config).run(EcosystemQuery(), encroached)

    rows = [(row.year, row.launches, row.into_partners, row.share, row.held) for row in report.encroachment]
    assert rows == [
        (2021, 2, 0, 0.0, pytest.approx(2 / 6)),
        (2022, 1, 1, 1.0, pytest.approx(4 / 6)),
    ]


def test_a_marketplace_with_too_few_dated_partners_has_no_yearly_encroachment(
    config: EcosystemConfig, encroached: EcosystemData
) -> None:
    strict = config.model_copy(update={"min_publishers": 50})

    report = EcosystemAnalysis(strict).run(EcosystemQuery(), encroached)

    assert report.encroachment == []
    assert {row.precedence for row in report.precedences} >= {Precedence.BEFORE_DATES, Precedence.PARTNERS_FIRST}


def test_the_query_restricts_the_marketplaces(config: EcosystemConfig, shared: EcosystemData) -> None:
    report = EcosystemAnalysis(config).run(EcosystemQuery(providers=[AZURE, GCP]), shared)

    assert {row.provider for row in report.reach} == {AZURE, GCP}
    assert report.precedences == []


def test_without_listings_nothing_is_measured(config: EcosystemConfig) -> None:
    report = EcosystemAnalysis(config).run(EcosystemQuery(), EcosystemData())

    assert report.reach == []
    assert report.shares == []


def test_the_loader_keeps_website_dates_and_drops_excluded_categories() -> None:
    launched = datetime(2019, 5, 1, tzinfo=UTC)
    items = [
        SimpleNamespace(
            service_categories=["database", "other"], added_from=DateSource.WEBSITE, added_at=launched, deleted_at=None
        ),
        SimpleNamespace(service_categories=["queue"], added_from=DateSource.CRAWL, added_at=launched, deleted_at=None),
        SimpleNamespace(
            service_categories=["other"], added_from=DateSource.WEBSITE, added_at=launched, deleted_at=None
        ),
    ]
    storage = MagicMock()
    storage.matrices.publisher_listings = AsyncMock(return_value=[listing(AZURE, "Acme", 2020, ["database"])])
    storage.catalogues.items = AsyncMock(side_effect=lambda provider: (None, items) if provider is AWS else None)
    config = EcosystemConfig(excluded_categories=["other"], platforms=[AWS, GCP])

    data = asyncio.run(EcosystemLoader(config).load(storage))

    assert [(row.year, row.categories) for row in data.products] == [(2019, ["database"]), (None, ["queue"])]
    assert len(data.listings) == 1


def test_the_repository_configuration_loads() -> None:
    config = EcosystemConfigLoader().load()

    assert config.platforms
    assert config.pairs
    assert config.doc_years
    assert all(provider in config.own_publishers for provider in config.platforms)


def test_an_invalid_configuration_is_reported(tmp_path: Path) -> None:
    path = tmp_path / "ecosystems.yaml"
    path.write_text("min_publishers: 0\n", encoding="utf-8")

    with pytest.raises(EcosystemFileError):
        EcosystemConfigLoader().load(path)


@pytest.mark.parametrize(
    ("group", "values"),
    [
        ("controls", list(EcosystemControl)),
        ("columns", list(EcosystemColumn)),
        ("cards", list(EcosystemCard)),
        ("precedence", list(Precedence)),
        ("overview", list(EcosystemFinding)),
    ],
)
def test_every_control_column_card_and_precedence_is_explained(group: str, values: List[str]) -> None:
    help_texts = EcosystemHelpLoader().load()

    assert [value for value in values if help_texts.entry(group, str(value)) is None] == []
