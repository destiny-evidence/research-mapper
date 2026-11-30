"""Collecting the ids a DESTINY search matches, without the references themselves."""

import logging
from collections.abc import Collection

from destiny_sdk.references import ReferenceIDSearchResult
from destiny_sdk.search import AnnotationFilter

from research_mapper.config import get_destiny_client
from research_mapper.taxonomy import COMMUNITY_ANNOTATION_LABELS, RepoCommunity

logger = logging.getLogger(__name__)

# Returning up to 10,000 ids, or a concept-only search, is heavier server-side than a
# page of a narrow Lucene search: the client's 10s default isn't enough.
IDS_TIMEOUT = 60


def community_filter(community: RepoCommunity) -> AnnotationFilter | None:
    """The annotation scoping a search to one repository community; None for ALL."""
    if community not in COMMUNITY_ANNOTATION_LABELS:
        return None
    return AnnotationFilter(
        scheme="domain-inclusion", label=COMMUNITY_ANNOTATION_LABELS[community]
    )


def search_reference_ids(
    query: str,
    community: RepoCommunity,
    concepts: list[str | Collection[str]] | None = None,
    sort: str | None = None,
) -> ReferenceIDSearchResult:
    """
    The ids of the references a search matches, in result order, up to DESTINY's
    window of 10,000 (MAX_RETRIEVABLE), with the exact total.

    The SDK has the response model but no method for /references/search/ids/ yet, so
    this sends the parameters its `search()` would, through the same authenticated
    client. Swap it for the SDK's method once there is one.
    :param query: the search query in Lucene syntax, "*" for every reference
    :param community: the repository community to scope the search to
    :param concepts: concept IRI filters, AND'd across entries and OR'd within one
    :param sort: the field to sort by, "-" first for descending; relevance if omitted
    """
    params: dict[str, object] = {"q": query}
    if (scope := community_filter(community)) is not None:
        params["annotation"] = [str(scope)]
    if concepts:
        params["concept"] = [
            concept if isinstance(concept, str) else ",".join(concept)
            for concept in concepts
        ]
    if sort:
        params["sort"] = sort

    response = (
        get_destiny_client()
        .get_client()
        .get("/references/search/ids/", params=params, timeout=IDS_TIMEOUT)
    )
    response.raise_for_status()
    result = ReferenceIDSearchResult.model_validate(response.json())
    logger.info(
        "search_reference_ids(%s) returned %d of %d",
        query,
        len(result.reference_ids),
        result.total.count,
    )
    return result
