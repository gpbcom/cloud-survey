from __future__ import annotations

# Standard Library Imports.
from enum import StrEnum, unique


@unique
class CivoFooterColumn(StrEnum):
    """Enums representing the footer columns of the Civo website listing products, also naming the hub pages.

    Attributes:
        PUBLIC_CLOUD (str): The public cloud column.
        PRIVATE_CLOUD (str): The private cloud column.
        CIVO_AI (str): The Civo AI column.
    """

    PUBLIC_CLOUD = "Public Cloud"
    PRIVATE_CLOUD = "Private Cloud"
    CIVO_AI = "Civo AI"


@unique
class CivoPricingAnchor(StrEnum):
    """Enums representing the anchors of the Civo pricing navigation entries.

    Attributes:
        KUBERNETES (str): The Kubernetes clusters.
        COMPUTE_INSTANCES (str): The compute instances.
        DATABASES (str): The managed databases.
        LOAD_BALANCERS (str): The load balancers.
        VOLUMES (str): The block storage volumes.
        NVIDIA_GPUS (str): The NVIDIA GPU instances.
        DATA_TRANSFER (str): The data transfer, not a product.
    """

    KUBERNETES = "#kubernetes"
    COMPUTE_INSTANCES = "#compute-instances"
    DATABASES = "#databases"
    LOAD_BALANCERS = "#load-balancers"
    VOLUMES = "#volumes"
    NVIDIA_GPUS = "#nvidia-gpus"
    DATA_TRANSFER = "#data-transfer"


@unique
class CivoJsonLdField(StrEnum):
    """Enums representing the keys of the JSON-LD objects of the Civo hub pages.

    Attributes:
        HAS_OFFER_CATALOG (str): The offer catalogue of a service.
        ITEM_LIST_ELEMENT (str): The entries of an offer catalogue.
        NAME (str): The name of a node or an offer.
        DESCRIPTION (str): The description of an offer.
        URL (str): The link of an offer.
    """

    HAS_OFFER_CATALOG = "hasOfferCatalog"
    ITEM_LIST_ELEMENT = "itemListElement"
    NAME = "name"
    DESCRIPTION = "description"
    URL = "url"


@unique
class CivoPriceOption(StrEnum):
    """Enums representing the price options of a cell of the Civo pricing page (`data-option`).

    Attributes:
        HOURLY (str): The hourly price.
        MONTHLY (str): The monthly price.
    """

    HOURLY = "hourly"
    MONTHLY = "monthly"


@unique
class CivoPriceColumn(StrEnum):
    """Enums representing the hardware columns of the Civo pricing tables.

    Attributes:
        RAM (str): The memory.
        CPU (str): The cores.
        VCPU (str): The vCPUs.
        STORAGE (str): The storage.
    """

    RAM = "RAM"
    CPU = "CPU"
    VCPU = "vCPU"
    STORAGE = "Storage"


@unique
class CivoPricingGroup(StrEnum):
    """Enums representing the kinds of the price groups of the Civo pricing data (`type` of a group).

    Attributes:
        NODE_TABLE (str): The node sizes of a service (Kubernetes, compute), by family.
        GPU_TABLE (str): The GPU instance sizes, by model, on demand and per commitment term.
        DB_TABLE (str): The database sizes, by tier and by count of additional nodes.
        FLAT_RATE (str): A service priced by one unit (Object Store, volumes, load balancers).
        STATIC (str): A table of fixed texts (the free data transfer).
    """

    NODE_TABLE = "nodeTable"
    GPU_TABLE = "gpuTable"
    DB_TABLE = "dbTable"
    FLAT_RATE = "flatRate"
    STATIC = "static"


@unique
class CivoPricingField(StrEnum):
    """Enums representing the keys of the Civo pricing data embedded in the pricing page (Next.js flight data).

    Attributes:
        ZONES (str): The pricing zones, the default one first.
        HOURS_PER_MONTH (str): The hours a monthly price is counted for.
        GROUPS (str): The price groups of a zone.
        TYPE (str): The kind of a group (`CivoPricingGroup`), or the type of a fixed row.
        NAME (str): The name of a group, a family, a model or a tier.
        FAMILIES (str): The families of a node group.
        MODELS (str): The models of a GPU group.
        TIERS (str): The tiers of a database group.
        COMMITMENT_TERMS (str): The commitment terms of a GPU group, in months.
        SIZES (str): The sizes of a family, a model or a tier.
        SIZE (str): The name of a size.
        CONFIG (str): The GPUs of a GPU size.
        RAM (str): The memory of a size.
        CPU (str): The cores of a size.
        VCPU (str): The vCPUs of a GPU size.
        STORAGE (str): The storage of a size.
        DATA_TRANSFER (str): The data transfer of a size.
        HOURLY (str): The hourly price.
        MONTHLY (str): The monthly price.
        ON_DEMAND (str): The hourly on-demand price of a GPU size.
        ON_DEMAND_MONTHLY (str): The monthly on-demand price of a GPU size.
        COMMITMENT (str): The hourly commitment prices of a GPU size, by term.
        ADDITIONAL_NODES (str): The additional nodes of a database size.
        UNIT (str): The unit of a flat rate.
        TYPES (str): The fixed rows of a static group.
        PRICE (str): The price text of a fixed row.
    """

    ZONES = "zones"
    HOURS_PER_MONTH = "hoursPerMonth"
    GROUPS = "groups"
    TYPE = "type"
    NAME = "name"
    FAMILIES = "families"
    MODELS = "models"
    TIERS = "tiers"
    COMMITMENT_TERMS = "commitmentTerms"
    SIZES = "sizes"
    SIZE = "size"
    CONFIG = "config"
    RAM = "ram"
    CPU = "cpu"
    VCPU = "vcpu"
    STORAGE = "storage"
    DATA_TRANSFER = "dataTransfer"
    HOURLY = "hourly"
    MONTHLY = "monthly"
    ON_DEMAND = "onDemand"
    ON_DEMAND_MONTHLY = "onDemandMonthly"
    COMMITMENT = "commitment"
    ADDITIONAL_NODES = "additionalNodes"
    UNIT = "unit"
    TYPES = "types"
    PRICE = "price"
