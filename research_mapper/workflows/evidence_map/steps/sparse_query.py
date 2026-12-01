"""Turning the question into searches."""

import builtins
import logging
from typing import ClassVar

from pydantic import BaseModel, ValidationError

from research_mapper.config import reroll
from research_mapper.engine.registry import Step
from research_mapper.engine.views import AskSpec
from research_mapper.models.common import UserQuery
from research_mapper.models.sparse_search import MAX_RETRIEVABLE, SearchQuery
from research_mapper.taxonomy import RepoCommunity
from research_mapper.workflows.evidence_map import artifacts
from research_mapper.workflows.evidence_map.agent_loop import AgentLoop
from research_mapper.workflows.evidence_map.context import EvidenceMapContext
from research_mapper.workflows.evidence_map.pipeline import SparseQueryGenerator

logger = logging.getLogger(__name__)

CHOOSE_AMOUNTS = "choose_amounts"


class SparseQueryParams(BaseModel):
    """Inputs to enhance_sparse_query."""

    regenerate: bool = False


class EnhanceSparseQuery(Step[SparseQueryParams, EvidenceMapContext]):
    """Draft Lucene queries for the session question, test them against DESTINY, and
    keep the searches and amounts the user settles on.

    The agent suggests each query with its total and an amount to take. The user can
    edit, remove, run and add searches, and change each amount, before they are kept
    for retrieve_sparse_evidence to fetch.
    """

    type: ClassVar[str] = "enhance_sparse_query"
    Params: ClassVar[builtins.type[BaseModel]] = SparseQueryParams

    def run(self, ctx: EvidenceMapContext, params: SparseQueryParams) -> dict:
        """Suggest tested queries, then keep the searches and amounts the user chose."""

        def generate(seed: int) -> artifacts.SearchQueries:
            generator = SparseQueryGenerator()
            user_query = UserQuery(query=ctx.research_session.question)
            community = RepoCommunity(ctx.research_session.community)
            # A turn at a time, each saved as it comes: the UI shows them while the
            # agent works, and a restarted worker carries on from the last.
            with reroll(seed):
                prediction = AgentLoop(
                    ctx,
                    lambda step: generator.resume(
                        step, user_query=user_query, community=community
                    ),
                ).run()
            return artifacts.SearchQueries(
                queries=prediction.search_queries, reasoning=prediction.reasoning
            )

        suggested = ctx.get_or_generate_artifact(
            artifacts.SUGGESTED_SEARCH_QUERIES, generate, params.regenerate
        )

        answer = ctx.ask(
            CHOOSE_AMOUNTS,
            AskSpec(
                type="amounts",
                prompt="Which searches should we run, and how many of each one's "
                "results should go forward to screening? Edit, remove or add "
                "searches, and run each to see how many references it matches.",
                options=[
                    {
                        "id": str(i),
                        "label": query.query,
                        "value": query.model_dump(mode="json"),
                    }
                    for i, query in enumerate(suggested.queries)
                ],
                constraints={
                    "min": 1,
                    "unique": "query",
                    "allow_new": True,
                    "max_amount": MAX_RETRIEVABLE,
                },
            ),
        )
        chosen, skipped = _queries(answer)

        version = ctx.write_artifact(
            artifacts.SEARCH_QUERIES,
            artifacts.SearchQueries(queries=chosen, reasoning=suggested.reasoning),
        )
        return {
            "suggested": len(suggested.queries),
            "chosen": len(chosen),
            "skipped": skipped,
            "requested": sum(query.amount or 0 for query in chosen),
            "version": version,
        }


def _queries(answer: list[dict]) -> tuple[list[SearchQuery], int]:
    """
    The answered queries, and how many weren't valid Lucene. The UI only submits
    queries it has run, which DESTINY has parsed, so a skip means a client bypassed it.
    """
    queries = []
    for record in answer:
        try:
            queries.append(SearchQuery.model_validate(record))
        except ValidationError:
            logger.warning("skipping an invalid answered query: %s", record)
    return queries, len(answer) - len(queries)
