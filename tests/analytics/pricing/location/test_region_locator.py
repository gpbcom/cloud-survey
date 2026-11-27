from __future__ import annotations

import pytest

from analytics.pricing.file_loader import PricingFileLoader
from analytics.pricing.location.region_locator import RegionLocator
from conf import PRICE_REGIONS_PATH
from models.cloud.enums import CloudProvider
from models.pricing.enums import Redundancy, ResidencyRule, WorldArea
from models.pricing.location.country_location import CountryLocation
from models.pricing.location.region_catalog import RegionCatalog

AWS = ["us-east-1", "eu-west-1", "eu-west-3", "eu-central-1", "eu-west-3-wl1-cmn1", "global"]
SCALEWAY = ["fr-par-1", "fr-par-2", "nl-ams-1", "pl-waw-2", "global"]


@pytest.fixture(scope="module")
def catalog() -> RegionCatalog:
    return PricingFileLoader().load(RegionCatalog, PRICE_REGIONS_PATH)


@pytest.fixture
def locator(catalog: RegionCatalog) -> RegionLocator:
    return RegionLocator(catalog)


def country(catalog: RegionCatalog, code: str) -> CountryLocation:
    found = catalog.country(code)
    assert found is not None
    return found


class TestLocate:
    def test_a_curated_code_is_placed_exactly(self, locator: RegionLocator) -> None:
        place = locator.locate(CloudProvider.AWS, "eu-west-3")

        assert place is not None
        assert (place.country, place.city, place.zones) == ("fr", "Paris", 3)

    @pytest.mark.parametrize(
        ("provider", "code", "region"),
        [
            (CloudProvider.AWS, "us-east-1-bos-1", "us-east-1"),
            (CloudProvider.IBM, "eu-es-315021", "eu-es"),
            (CloudProvider.IBM, "us-south2d4a9b03", "us-south"),
            (CloudProvider.SCALEWAY, "fr-par-2", "fr-par"),
        ],
    )
    def test_a_stored_code_is_placed_by_the_longest_curated_prefix(
        self, locator: RegionLocator, provider: CloudProvider, code: str, region: str
    ) -> None:
        place = locator.locate(provider, code)

        assert place is not None
        assert place.code == region

    def test_a_city_in_the_name_is_guessed(self, locator: RegionLocator) -> None:
        place = locator.locate(CloudProvider.GCORE, "Frankfurt-2")

        assert place is not None
        assert place.country == "de"

    def test_a_code_without_clue_is_not_placed(self, locator: RegionLocator) -> None:
        assert locator.locate(CloudProvider.AWS, "zz-unknown") is None

    def test_the_area_comes_from_the_area_codes_then_the_country(self, locator: RegionLocator) -> None:
        assert locator.area(CloudProvider.GCP, "eu") is WorldArea.EUROPE
        assert locator.area(CloudProvider.AWS, "ap-northeast-1") is WorldArea.ASIA_PACIFIC
        assert locator.area(CloudProvider.AWS, "zz-unknown") is None


class TestChoose:
    def test_a_french_company_gets_the_nearest_region(self, locator: RegionLocator, catalog: RegionCatalog) -> None:
        choice = locator.choose(CloudProvider.AWS, AWS, country(catalog, "fr"), ResidencyRule.NEAREST)

        assert choice.eligible()
        assert choice.regions[0] == "eu-west-3"
        assert "eu-west-3-wl1-cmn1" in choice.regions, "the zones of the region are read with it"
        assert choice.label.startswith("eu-west-3 (Paris")
        assert choice.distance_km is not None
        assert choice.distance_km < 50

    def test_a_region_priced_per_zone_is_read_whole(self, locator: RegionLocator, catalog: RegionCatalog) -> None:
        choice = locator.choose(CloudProvider.SCALEWAY, SCALEWAY, country(catalog, "fr"), ResidencyRule.COUNTRY)

        assert choice.regions == ["fr-par-1", "fr-par-2", "global"]

    def test_a_swiss_company_bound_to_its_country_finds_no_region_at_scaleway(
        self, locator: RegionLocator, catalog: RegionCatalog
    ) -> None:
        choice = locator.choose(CloudProvider.SCALEWAY, SCALEWAY, country(catalog, "ch"), ResidencyRule.COUNTRY)

        assert not choice.eligible()
        assert "country" in choice.reason
        assert "Switzerland" in choice.reason

    def test_the_jurisdiction_keeps_the_european_union(self, locator: RegionLocator, catalog: RegionCatalog) -> None:
        choice = locator.choose(CloudProvider.AWS, AWS, country(catalog, "pl"), ResidencyRule.JURISDICTION)

        assert choice.regions[0] == "eu-central-1"

    def test_a_region_opened_later_is_left_out(self, locator: RegionLocator, catalog: RegionCatalog) -> None:
        early = locator.choose(CloudProvider.AWS, AWS, country(catalog, "fr"), ResidencyRule.COUNTRY, year=2016)
        later = locator.choose(CloudProvider.AWS, AWS, country(catalog, "fr"), ResidencyRule.COUNTRY, year=2017)

        assert not early.eligible()
        assert later.regions[0] == "eu-west-3"
        assert later.opened == 2017

    def test_a_multi_region_deployment_needs_two_regions(self, locator: RegionLocator, catalog: RegionCatalog) -> None:
        both = locator.choose(
            CloudProvider.AWS, AWS, country(catalog, "fr"), ResidencyRule.JURISDICTION, Redundancy.MULTI_REGION
        )
        alone = locator.choose(
            CloudProvider.AWS, AWS, country(catalog, "fr"), ResidencyRule.COUNTRY, Redundancy.MULTI_REGION
        )

        assert both.regions[:1] == ["eu-west-3"]
        assert len(both.label.split(" + ")) == 2
        assert not alone.eligible()

    def test_a_multi_zone_deployment_needs_a_region_with_zones(
        self, locator: RegionLocator, catalog: RegionCatalog
    ) -> None:
        choice = locator.choose(
            CloudProvider.AZURE,
            ["francesouth", "francecentral"],
            country(catalog, "fr"),
            ResidencyRule.COUNTRY,
            Redundancy.MULTI_ZONE,
        )

        assert choice.regions == ["francecentral"]

    def test_without_location_every_region_is_kept(self, locator: RegionLocator) -> None:
        choice = locator.choose(CloudProvider.AWS, AWS, None, ResidencyRule.NEAREST)

        assert set(choice.regions) == set(AWS)
        assert choice.label.startswith("every region")

    def test_the_regions_picked_replace_the_location(self, locator: RegionLocator, catalog: RegionCatalog) -> None:
        choice = locator.choose(
            CloudProvider.SCALEWAY, SCALEWAY, country(catalog, "fr"), ResidencyRule.COUNTRY, override=["nl-ams"]
        )
        missing = locator.choose(CloudProvider.SCALEWAY, SCALEWAY, None, ResidencyRule.ANYWHERE, override=["xx"])

        assert choice.overridden
        assert choice.regions == ["nl-ams-1", "global"], "the global prices apply at the regions picked too"
        assert not missing.eligible()
        assert missing.overridden

    def test_a_global_price_applies_at_the_sites(self, locator: RegionLocator, catalog: RegionCatalog) -> None:
        choice = locator.choose(CloudProvider.OVH, ["global"], country(catalog, "de"), ResidencyRule.COUNTRY)

        assert choice.regions == ["global"]
        assert choice.label.startswith("de1 (Frankfurt")

    def test_a_provider_not_curated_prices_global_at_its_headquarters(
        self, locator: RegionLocator, catalog: RegionCatalog
    ) -> None:
        choice = locator.choose(CloudProvider.ARUBA, ["global"], country(catalog, "it"), ResidencyRule.COUNTRY)

        assert choice.eligible()


    def test_a_region_picked_at_a_provider_pricing_global_reads_its_global_prices(self, locator: RegionLocator) -> None:
        choice = locator.choose(CloudProvider.OVH, ["global", "sgp1"], None, ResidencyRule.ANYWHERE, override=["gra"])

        assert choice.regions == ["global"]
        assert choice.label == "gra"
