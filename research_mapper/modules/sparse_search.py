import logging

import dspy

from research_mapper.models.common import UserQuery
from research_mapper.models.sparse_search import (
    MAX_RETRIEVABLE,
    LuceneQuery,
    QuerySuggestion,
    SearchQuery,
)
from research_mapper.modules.react import reasoning_from_history
from research_mapper.signatures.sparse_search import (
    GatherEvidenceFromSearchQuery,
    SuggestSearchQueries,
)
from research_mapper.taxonomy import RepoCommunity
from research_mapper.tools.sparse_search import QueryRunner, SearchReferencesTool

logger = logging.getLogger(__name__)


# Turns for the query agent: enough to draft a handful of queries, run each, read a
# later page of the promising ones and narrow the broad ones.
QUERY_TURNS = 12


class SparseQueryGenerator(dspy.Module):
    """
    An agent that drafts Lucene search queries for a user's query, tests them against
    the DESTINY repository, and suggests each with how many of its results to take.
    """

    def __init__(self, max_iters: int = QUERY_TURNS) -> None:
        self.max_iters = max_iters

    def forward(
        self, user_query: UserQuery, community: RepoCommunity
    ) -> dspy.Prediction:
        """
        Suggests search queries for a user's query.
        :param user_query: the user query to generate search queries for
        :param community: the repository community the queries will search
        :return: a Prediction wrapping the suggested search_queries, each a SearchQuery
            with DESTINY's total and an amount it can reach, and the agent's reasoning
        """
        logger.info("Generating Lucene queries for: %s", user_query.query)
        runner = QueryRunner(community)
        agent = dspy.ReAct(
            signature=SuggestSearchQueries,
            tools=[runner.run_query],
            max_iters=self.max_iters,
        )
        prediction = agent(original_query=user_query)
        queries = _counted(prediction.search_queries, runner)
        logger.debug("Suggested queries: %s", queries)
        return dspy.Prediction(
            search_queries=queries, reasoning=reasoning_from_history(prediction.history)
        )


def _counted(
    suggestions: list[QuerySuggestion], runner: QueryRunner
) -> list[SearchQuery]:
    """
    The agent's suggestions with DESTINY's totals, each once, the amount cut to what
    the query can reach. A suggestion DESTINY refuses to run is dropped.
    """
    queries: list[SearchQuery] = []
    for suggestion in suggestions:
        if any(query.query == suggestion.query for query in queries):
            continue
        try:
            total = runner.total(suggestion.query)
        except Exception:  # noqa: BLE001 - one bad suggestion mustn't lose the rest
            logger.warning("Dropping a suggestion DESTINY won't run: %s", suggestion)
            continue
        queries.append(
            SearchQuery(
                query=suggestion.query,
                total=total,
                amount=min(suggestion.amount, total, MAX_RETRIEVABLE),
                rationale=suggestion.rationale,
            )
        )
    return queries


class EvidenceRetriever(dspy.Module):
    """
    Dispatches a DSPy subagent to retrieve Evidence from the DESTINY repository for a single
    Lucene search query. Intended to be driven over many search queries via `dspy.Module.batch`.
    """

    def forward(
        self,
        user_query: UserQuery,
        search_query: LuceneQuery,
        community: RepoCommunity,
    ) -> dspy.Prediction:
        """
        Retrieves Evidence for a single search query.
        :param user_query: the original user query, for context
        :param search_query: the search query to retrieve evidence for
        :param community: the repository community to scope the search to
        :return: a Prediction wrapping the retrieved evidence, alongside the subagent's
            search_summary, stopping_reason, and reasoning
        """
        tool = SearchReferencesTool(search_query, community)
        subagent = dspy.ReAct(
            signature=GatherEvidenceFromSearchQuery,
            tools=[tool.search_references],
            max_iters=5,
        )
        prediction = subagent(original_query=user_query, search_query=search_query)

        logger.info("Found %d new items for: %s", len(tool.retrieved), search_query)
        logger.debug(
            "Search summary for %s: %s", search_query, prediction.search_summary
        )
        logger.info(
            'Agent stopped searching for %s because: "%s"',
            search_query,
            prediction.stopping_reason,
        )
        return dspy.Prediction(
            evidence=list(tool.retrieved.values()),
            search_summary=prediction.search_summary,
            stopping_reason=prediction.stopping_reason,
            reasoning=reasoning_from_history(prediction.history),
        )
