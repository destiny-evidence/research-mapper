import logging
from typing import Annotated, Any

from research_mapper.config import get_destiny_client
from research_mapper.destiny import evidence_from_destiny_reference
from research_mapper.models.common import EvidencePage, RetrievalPageResult
from research_mapper.models.sparse_search import (
    MAX_RETRIEVABLE,
    LuceneQuery,
    check_query,
)
from research_mapper.taxonomy import RepoCommunity
from research_mapper.tools.reference_ids import community_filter

logger = logging.getLogger(__name__)


def search_references(
    query: Annotated[LuceneQuery, "The search query in Lucene syntax."],
    community: RepoCommunity,
    start_year: Annotated[int | None, "The start year for filtering results."] = None,
    end_year: Annotated[int | None, "The end year for filtering results."] = None,
    sort: Annotated[
        str | None,
        "The field to sort the results by. Prefix a field with '-' to sort in descending order. If omitted, will sort by relevance score descending.",
    ] = None,
    page: Annotated[int, "The page number of the results to retrieve."] = 1,
) -> EvidencePage:
    """Search the DESTINY evidence repository for references, scoped to a single
    repository community via its domain-inclusion annotation, or to none for ALL.
    Returns a page of matching references, plus total-match metadata."""
    logger.debug(
        "search_references(query=%s, community=%s, start_year=%s, end_year=%s, sort=%s, page=%s)",
        query.query,
        community,
        start_year,
        end_year,
        sort,
        page,
    )
    client = get_destiny_client()

    result = client.search(
        query=query.query,
        start_year=start_year,
        end_year=end_year,
        annotations=[scope] if (scope := community_filter(community)) else None,
        sort=sort,
        page=page,
    )

    evidence = [evidence_from_destiny_reference(ref) for ref in result.references]
    logger.debug("search_references returned %d results", len(evidence))
    return EvidencePage(
        evidence=evidence,
        total_count=result.total.count,
        is_total_lower_bound=result.total.is_lower_bound,
    )


class SearchReferencesTool:
    """
    A version of the search_references tool fixed to a single search query and
    repository community. Results are accumulated into `retrieved`, keyed by
    destiny_id, so the caller can access all fetched Evidence regardless of what the
    LLM puts in its output field.
    """

    def __init__(self, query: LuceneQuery, community: RepoCommunity) -> None:
        """
        :param query: the query to fix the tool with
        :param community: the repository community to fix the tool with
        """
        self.query = query
        self.community = community
        self.retrieved: dict = {}

    def search_references(
        self,
        start_year: Annotated[
            int | None, "The start year for filtering results."
        ] = None,
        end_year: Annotated[int | None, "The end year for filtering results."] = None,
        sort: Annotated[
            str | None,
            "The field to sort the results by. Prefix a field with '-' to sort in descending order. If omitted, will sort by relevance score descending.",
        ] = None,
        page: Annotated[int, "The page number of the results to retrieve."] = 1,
    ) -> RetrievalPageResult:
        """Search the DESTINY evidence repository for references, as a page of
        structured summaries (title/abstract/year/venue) plus pagination metadata —
        enough to judge relevance and decide when to stop."""
        page_result = search_references(
            query=self.query,
            community=self.community,
            start_year=start_year,
            end_year=end_year,
            sort=sort,
            page=page,
        )
        self.retrieved.update({ev.destiny_id: ev for ev in page_result.evidence})
        return RetrievalPageResult.from_page(page_result)


# DESTINY serves 20 results a page, and no page past its 10,000-result window.
PAGE_SIZE = 20
LAST_PAGE = MAX_RETRIEVABLE // PAGE_SIZE


class QueryRunner:
    """
    search_references for an agent drafting queries: any query, fixed to one
    repository community. It remembers the total each query it ran matched, so the
    caller reports DESTINY's counts rather than whatever the agent writes down.
    """

    def __init__(self, community: RepoCommunity) -> None:
        """
        :param community: the repository community to fix the tool with
        """
        self.community = community
        self.totals: dict[str, int] = {}

    def run_query(
        self,
        query: Annotated[str, "The search query, in Lucene syntax."],
        page: Annotated[
            int,
            f"The page of results to read, {PAGE_SIZE} to a page in relevance order, "
            f"from 1 to {LAST_PAGE}.",
        ] = 1,
    ) -> RetrievalPageResult:
        """Run a search query against the DESTINY evidence repository. Returns one
        page of results (title/abstract/year/venue), how many references the query
        matches in all, and how many of those can be retrieved (at most 10,000).
        Use it to judge a query before suggesting it. Fields: title, abstract,
        authors, publication_year; operators in capitals; terms without one are ORed."""
        lucene = LuceneQuery(query=query)
        check_query(lucene.query)
        result = search_references(query=lucene, community=self.community, page=page)
        self.totals[lucene.query] = result.total_count
        return RetrievalPageResult.from_page(result, number=page)

    def remember(self, query: str, observation: Any) -> None:
        """Take a total from a run_query result saved earlier, for a resumed run."""
        page = RetrievalPageResult.model_validate(observation)
        self.totals[LuceneQuery(query=query).query] = page.total_count

    def total(self, query: str) -> int:
        """The query's total, running it if the agent never did."""
        if query not in self.totals:
            self.run_query(query)
        return self.totals[query]
