from __future__ import annotations

# Standard Library Imports.
from enum import StrEnum, unique


@unique
class AwsIndexField(StrEnum):
    """Enums representing the fields read in the indexes of the AWS Price List archive.

    Attributes:
        OFFERS (str): The offers of the offer index, by code.
        VERSION_INDEX (str): The path of an offer's version index.
        VERSIONS (str): The versions of a version index, by version identifier.
        EFFECTIVE_BEGIN (str): The day a version took effect.
    """

    OFFERS = "offers"
    VERSION_INDEX = "versionIndexUrl"
    VERSIONS = "versions"
    EFFECTIVE_BEGIN = "versionEffectiveBeginDate"


@unique
class AwsVersionMeta(StrEnum):
    """Enums representing the request meta of the AWS archive survey, and its values.

    Attributes:
        STAGE (str): Which index is read.
        OFFER (str): The offer whose version index is read.
        OFFER_INDEX (str): The stage of the offer index.
    """

    STAGE = "aws_stage"
    OFFER = "aws_offer"
    OFFER_INDEX = "offer-index"
