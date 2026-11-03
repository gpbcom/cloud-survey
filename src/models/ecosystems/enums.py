from __future__ import annotations

# Standard Library Imports.
from enum import StrEnum, unique


@unique
class EcosystemCard(StrEnum):
    """Enums representing the cards of the Ecosystem cooperation section, and the blocks of its generated document.

    Attributes:
        CONTROLS (str): The controls and the marketplaces: their publishers and how many list elsewhere too.
        SHARED (str): The share of each marketplace's publishers also listed on each other marketplace, today.
        DEGREE (str): How many publishers list on one, two, three or more marketplaces.
        SERIES (str): The shared publishers of the configured pairs, by year of dated listing.
        PRECEDENCE (str): Per platform, the categories its partners entered before it, and the reverse.
        ENCROACHMENT (str): Per platform and year, its launches into categories its partners already held.
    """

    CONTROLS = "controls"
    SHARED = "shared"
    DEGREE = "degree"
    SERIES = "series"
    PRECEDENCE = "precedence"
    ENCROACHMENT = "encroachment"


@unique
class EcosystemColumn(StrEnum):
    """Enums representing the columns of the ecosystem-cooperation tables.

    Attributes:
        MARKETPLACE (str): The marketplace (named after its cloud provider).
        LISTINGS (str): Its live listings with a publisher.
        PUBLISHERS (str): Its distinct publishers.
        DATED (str): The share of its listings with a date published by the marketplace.
        FIRST_YEAR (str): The year of its earliest dated listing.
        MULTIHOMED (str): The share of its publishers also listed on another marketplace.
        ON_LEADERS (str): The share of its publishers also listed on a leader's marketplace.
        SHARE (str): The share of the row's publishers also listed on the column's marketplace.
        JACCARD (str): The publishers of both marketplaces over the publishers of either.
        SHARED (str): The number of publishers of both marketplaces.
        MARKETPLACES (str): The number of marketplaces a publisher lists on.
        YEAR (str): The year.
        PLATFORM (str): The provider whose own products and marketplace are compared.
        COMPARED (str): The share of partners-first categories among those both dated.
        LAUNCHES (str): The platform's dated launches of the year.
        INTO_PARTNERS (str): Those into a category its partners already held.
        INTO_SHARE (str): The share of the launches into partners' categories.
        HELD (str): The share of the platform's categories its partners held before the year: the share expected
            from launches spread at random over them.
    """

    MARKETPLACE = "marketplace"
    LISTINGS = "listings"
    PUBLISHERS = "publishers"
    DATED = "dated"
    FIRST_YEAR = "first-year"
    MULTIHOMED = "multihomed"
    ON_LEADERS = "on-leaders"
    SHARE = "share"
    JACCARD = "jaccard"
    SHARED = "shared"
    MARKETPLACES = "marketplaces"
    YEAR = "year"
    PLATFORM = "platform"
    COMPARED = "compared"
    LAUNCHES = "launches"
    INTO_PARTNERS = "into-partners"
    INTO_SHARE = "into-share"
    HELD = "held"


@unique
class EcosystemControl(StrEnum):
    """Enums representing the controls of the Ecosystem cooperation section.

    Attributes:
        RUN (str): Read the marketplaces and the catalogues, then compute every measure.
    """

    RUN = "run"


@unique
class Precedence(StrEnum):
    """Enums representing who entered a taxonomy category first on a platform: the provider or its partners.

    Attributes:
        PARTNERS_FIRST (str): A partner's dated listing is older than the provider's first dated product.
        SAME_YEAR (str): Both entered the same year.
        PLATFORM_FIRST (str): The provider's first dated product is older than its partners' first dated listing, and
            falls when the marketplace already had enough dated partners to tell.
        BEFORE_DATES (str): The provider entered before the marketplace's dates become usable: an older partner may
            have been delisted, so who came first cannot be told.
        UNDATED (str): Both are present, but one side has no date.
        PARTNERS_ONLY (str): Only partners list in the category: a complement left to them.
        PLATFORM_ONLY (str): Only the provider offers products in the category.
    """

    PARTNERS_FIRST = "partners-first"
    SAME_YEAR = "same-year"
    PLATFORM_FIRST = "platform-first"
    BEFORE_DATES = "before-dates"
    UNDATED = "undated"
    PARTNERS_ONLY = "partners-only"
    PLATFORM_ONLY = "platform-only"


@unique
class EcosystemFinding(StrEnum):
    """Enums representing the headline figures and findings of the ecosystem-cooperation overview.

    Attributes:
        MARKETPLACES (str): The number of marketplaces measured (a tile).
        PUBLISHERS (str): The number of distinct publishers (a tile).
        MULTIHOMED (str): The share of the publishers listed on two marketplaces or more (a tile).
        REACH (str): The marketplaces whose publishers list elsewhere the most and the least.
        SHARED (str): The pair of focus marketplaces sharing the most publishers.
        DEGREE (str): How the publishers spread over the marketplaces.
        SERIES (str): The configured pair whose shared share moved the most over the years.
        PRECEDENCE (str): The platform whose partners entered its categories first the most often.
        ENCROACHMENT (str): The platform launching the most into its partners' categories in the latest year.
    """

    MARKETPLACES = "marketplaces"
    PUBLISHERS = "publishers"
    MULTIHOMED = "multihomed"
    REACH = "reach"
    SHARED = "shared"
    DEGREE = "degree"
    SERIES = "series"
    PRECEDENCE = "precedence"
    ENCROACHMENT = "encroachment"
