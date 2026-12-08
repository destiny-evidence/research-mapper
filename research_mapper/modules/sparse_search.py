import logging
from typing import Any

import dspy

from research_mapper.models.common import RetrievalPageResult, UserQuery
from research_mapper.models.sparse_search import (
    MAX_RETRIEVABLE,
    LuceneQuery,
    QuerySuggestion,
    SearchQuery,
)
from research_mapper.models.react import AgentCall
from research_mapper.modules.react import (
    NOT_RUN,
    SUBMIT,
    ResumableReAct,
    describe_call,
    reasoning_from_history,
    shorten,
)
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

    Driven a call at a time by `resume`, so a workflow step can save each turn as it happens;
    calling the module runs it straight through.
    """

    def __init__(self, max_iters: int = QUERY_TURNS) -> None:
        self.max_iters = max_iters
        self._runner: QueryRunner | None = None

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
        result = self.resume(None, user_query=user_query, community=community)
        while isinstance(result, AgentCall):
            result = self.resume(result, user_query=user_query, community=community)
        return result

    def resume(
        self,
        call: AgentCall | None,
        user_query: UserQuery,
        community: RepoCommunity,
        guidance: str = "",
    ) -> AgentCall | dspy.Prediction:
        """
        Advances a run by one call, as ResumableReAct.resume does: `call` is the call
        to run next, or None to start. The queries' totals are kept across calls, and
        taken from the trajectory when a saved run is picked up.
        :return: the next proposed AgentCall, or the Prediction once the agent submits
        """
        if call is None:
            logger.info("Generating Lucene queries for: %s", user_query.query)
        runner = self._runner_for(community, call)
        agent = ResumableReAct(
            signature=SuggestSearchQueries,
            tools=[runner.run_query],
            max_iters=self.max_iters,
        )
        result = agent.resume(call, original_query=user_query, guidance=guidance)
        if isinstance(result, AgentCall):
            return result
        queries = _counted(result.search_queries, runner)
        logger.debug("Suggested queries: %s", queries)
        return dspy.Prediction(
            search_queries=queries,
            reasoning=result.reasoning,
            trajectory=result.trajectory,
        )

    def _runner_for(
        self, community: RepoCommunity, call: AgentCall | None
    ) -> QueryRunner:
        if self._runner is None or self._runner.community != community or call is None:
            self._runner = QueryRunner(community)
            if call is not None:
                _remember_totals(self._runner, call.trajectory)
        return self._runner


# Ways a user can steer a fresh suggestion, relative to the one before it.
NUDGES: dict[str, str] = {
    "recall": (
        "Aim for higher recall: find more of the relevant evidence, accepting that "
        "more of what's found will turn out irrelevant. Broaden terms (synonyms, word "
        "families, abstract: as well as title:), add queries for parts of the "
        "question the earlier suggestion missed, and take more of each query's "
        "results."
    ),
    "precision": (
        "Aim for higher precision: keep to evidence clearly on the question, "
        "accepting that some relevant work will be missed. Narrow with title:, "
        "phrases and AND, drop queries whose later pages drift off topic, and take "
        "fewer of each query's results."
    ),
}


def guidance_for(nudge: str | None, previous: list[SearchQuery]) -> str:
    """
    What to tell the agent when the user asks for a suggestion steered one way: the
    steer, and the earlier suggestion it's relative to. Empty without a steer.
    """
    if nudge is None:
        return ""
    lines = [NUDGES[nudge]]
    if previous:
        lines.append("The earlier suggestion was:")
        lines += [
            f"- {query.query} (matches {query.total if query.total is not None else '?'}"
            f", took {query.amount if query.amount is not None else '?'})"
            for query in previous
        ]
    return "\n".join(lines)


def _remember_totals(runner: QueryRunner, trajectory: dict) -> None:
    """The totals of the queries a saved run already ran."""
    idx = 0
    while f"tool_name_{idx}" in trajectory:
        observation = trajectory.get(f"observation_{idx}")
        query = (trajectory.get(f"tool_args_{idx}") or {}).get("query")
        if (
            trajectory[f"tool_name_{idx}"] == RUN_QUERY
            and query
            and observation is not None
            and not trajectory.get(f"error_{idx}")
        ):
            try:
                runner.remember(query, observation)
            except ValueError:
                logger.debug("No total in a saved run_query result: %s", query)
        idx += 1


RUN_QUERY = QueryRunner.run_query.__name__


def describe_query_call(tool: str, args: dict, observation: Any) -> tuple[str, str]:
    """A query agent's call, read plainly: the query run, and what it matched."""
    if tool == SUBMIT:
        suggested = args.get("search_queries") or []
        noun = "query" if len(suggested) == 1 else "queries"
        return f"Suggested {len(suggested)} search {noun}", ""
    if tool != RUN_QUERY:
        return describe_call(tool, args, observation)
    page = args.get("page") or 1
    summary = f"Ran {args.get('query', '')}" + (f" (page {page})" if page > 1 else "")
    if observation is NOT_RUN:
        return summary, ""
    if not isinstance(observation, dict | RetrievalPageResult):
        # A failed call's observation is its error.
        return summary, shorten(observation)
    result = RetrievalPageResult.model_validate(observation)
    matches = f"{result.total_count:,}{'+' if result.is_total_lower_bound else ''}"
    noun = "match" if result.total_count == 1 else "matches"
    reach = (
        f", the first {result.retrievable:,} retrievable"
        if result.retrievable is not None and result.retrievable < result.total_count
        else ""
    )
    return summary, f"{matches} {noun}{reach}"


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
