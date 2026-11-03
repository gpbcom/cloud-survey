from __future__ import annotations

# Standard Library Imports.
from enum import StrEnum, unique


@unique
class NicheCard(StrEnum):
    """Enums representing the cards of the Niche dynamics section, and the blocks of its generated document.

    Attributes:
        CONTROLS (str): The controls and the coverage of the dated catalogues.
        BREADTH (str): The Levins niche breadth of each provider, by year.
        OVERLAP (str): The MacArthur-Levins overlap of every pair of providers, for one year.
        PAIRS (str): The overlap of the configured pairs, by year.
        MARKET (str): The median and spread of the overlaps of all providers, by year.
    """

    CONTROLS = "controls"
    BREADTH = "breadth"
    OVERLAP = "overlap"
    PAIRS = "pairs"
    MARKET = "market"


@unique
class NicheColumn(StrEnum):
    """Enums representing the columns of the niche-dynamics tables.

    Attributes:
        PROVIDER (str): The provider.
        PRODUCTS (str): Its live products with a kept domain.
        DATED (str): Those dated by a launch date.
        DATED_SHARE (str): The share of them dated.
        BREADTH (str): The Levins breadth.
        STANDARDIZED (str): The breadth on a 0-1 scale.
        OCCUPIED (str): The domains occupied.
        RIVAL (str): The other provider of a pair.
        ALPHA (str): The MacArthur-Levins overlap, the pressure of the rival on the provider.
        PIANKA (str): The symmetric Pianka overlap.
        YEAR (str): The year.
        PROVIDERS (str): The providers compared that year.
        MEDIAN (str): The median overlap.
        P10 (str): The 10th percentile of the overlaps.
        P90 (str): The 90th percentile of the overlaps.
        LEADERS (str): The mean overlap among the leaders.
    """

    PROVIDER = "provider"
    PRODUCTS = "products"
    DATED = "dated"
    DATED_SHARE = "dated-share"
    BREADTH = "breadth"
    STANDARDIZED = "standardized"
    OCCUPIED = "occupied"
    RIVAL = "rival"
    ALPHA = "alpha"
    PIANKA = "pianka"
    YEAR = "year"
    PROVIDERS = "providers"
    MEDIAN = "median"
    P10 = "p10"
    P90 = "p90"
    LEADERS = "leaders"


@unique
class NicheControl(StrEnum):
    """Enums representing the controls of the Niche dynamics section.

    Attributes:
        RUN (str): Read the dated catalogues and compute every measure.
        YEAR (str): The year of the overlap matrix.
    """

    RUN = "run"
    YEAR = "year"


@unique
class NicheFinding(StrEnum):
    """Enums representing the headline figures and findings of the niche-dynamics overview.

    Attributes:
        CATALOGUES (str): The number of catalogues measured (a tile).
        YEARS (str): The number of years measured (a tile).
        DOMAINS (str): The number of domains of the taxonomy (a tile).
        OVERLAPS (str): The number of overlaps measured (a tile).
        COVERAGE (str): The least dated catalogue.
        BREADTH (str): The broadest and the narrowest niches of the latest year.
        OVERLAP (str): The strongest overlap of the latest year.
        PAIRS (str): The configured pair whose overlap moved the most.
        MARKET (str): How the median overlap moved over the years.
    """

    CATALOGUES = "catalogues"
    YEARS = "years"
    DOMAINS = "domains"
    OVERLAPS = "overlaps"
    COVERAGE = "coverage"
    BREADTH = "breadth"
    OVERLAP = "overlap"
    PAIRS = "pairs"
    MARKET = "market"
