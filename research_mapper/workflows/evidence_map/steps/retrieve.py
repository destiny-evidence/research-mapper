"""Fetching evidence from DESTINY.

No model is involved: the user has decided how many of each search's results go
forward, and the ids of that many are collected from DESTINY, in its order, and
recorded.
Their metadata is looked up later, a batch at a time, by the steps that need it.
"""

import builtins
import logging
from collections import Counter
from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel

from research_mapper.engine.registry import Step
from research_mapper.engine.views import AskSpec
from research_mapper.models.sparse_search import MAX_RETRIEVABLE, SearchQuery
from research_mapper.taxonomy import RepoCommunity
from research_mapper.tools.reference_ids import search_reference_ids
from research_mapper.workflows.evidence_map import artifacts
from research_mapper.workflows.evidence_map.context import EvidenceMapContext
from research_mapper.workflows.evidence_map.enums import SessionReferenceStage
from research_mapper.workflows.evidence_map.views import RefRow

logger = logging.getLogger(__name__)

RETRIEVING = "retrieving evidence"

SPARSE_MODE = "sparse"
TAXONOMY_MODE = "taxonomy"

CHOOSE_CONCEPT_AMOUNT = "choose_concept_amount"


def _record(
    ctx: EvidenceMapContext, destiny_ids: list[UUID], provenance: dict
) -> set[UUID]:
    """Record references against this session, and return the ids seen."""
    ctx.record_references(
        [RefRow(destiny_id, provenance) for destiny_id in destiny_ids]
    )
    return set(destiny_ids)


class RetrieveSparseEvidenceParams(BaseModel):
    """Inputs to retrieve_sparse_evidence."""


class RetrieveSparseEvidence(Step[RetrieveSparseEvidenceParams, EvidenceMapContext]):
    """Retrieve, for each chosen search, as many of its results as the user chose,
    and summarise what each brought in once overlaps are kept once."""

    type: ClassVar[str] = "retrieve_sparse_evidence"
    Params: ClassVar[builtins.type[BaseModel]] = RetrieveSparseEvidenceParams

    def run(
        self, ctx: EvidenceMapContext, params: RetrieveSparseEvidenceParams
    ) -> dict:
        """Record the ids of each search's first `amount` results, then summarise."""
        chosen = ctx.require_artifact(artifacts.SEARCH_QUERIES).queries
        community = RepoCommunity(ctx.research_session.community)
        before = ctx.count_references(*SessionReferenceStage)

        ctx.progress(0, len(chosen), note=RETRIEVING)
        found_by: list[tuple[SearchQuery, list[UUID] | None]] = []
        failed = 0
        for done, query in enumerate(chosen, start=1):
            ids: list[UUID] | None = []
            if query.amount:
                try:
                    found = search_reference_ids(query.query, community)
                except Exception:  # noqa: BLE001 - one failed search mustn't lose the rest
                    logger.exception("retrieval failed for query %s", query.query)
                    failed += 1
                    ids = None
                else:
                    ids = found.reference_ids[: query.amount]
                    query = query.model_copy(update={"total": found.total.count})
                    _record(
                        ctx,
                        ids,
                        {
                            "mode": SPARSE_MODE,
                            "query": query.query,
                            "total": query.total,
                            "amount": len(ids),
                        },
                    )
            found_by.append((query, ids))
            ctx.progress(done, len(chosen), failed=failed, note=RETRIEVING)

        after = ctx.count_references(*SessionReferenceStage)
        summary = _summarise(found_by, new=after - before)
        version = ctx.write_artifact(artifacts.RETRIEVAL_SUMMARY, summary)
        return {
            "queries": len(chosen),
            "failed": failed,
            "requested": summary.requested,
            "references": summary.distinct,
            "duplicates": summary.duplicates,
            "new": summary.new,
            "version": version,
        }


def _summarise(
    found_by: list[tuple[SearchQuery, list[UUID] | None]], new: int
) -> artifacts.RetrievalSummary:
    """Each search's counts, and how much the searches overlapped. `None` ids mark a
    search that failed."""
    counts = Counter(destiny_id for _, ids in found_by for destiny_id in set(ids or []))
    queries = [
        artifacts.QueryRetrieval(
            query=query.query,
            total=query.total,
            amount=query.amount or 0,
            retrieved=len(ids or []),
            unique=sum(1 for destiny_id in set(ids or []) if counts[destiny_id] == 1),
            failed=ids is None,
        )
        for query, ids in found_by
    ]
    retrieved = sum(item.retrieved for item in queries)
    return artifacts.RetrievalSummary(
        queries=queries,
        requested=sum(item.amount for item in queries),
        retrieved=retrieved,
        distinct=len(counts),
        duplicates=retrieved - len(counts),
        new=new,
        failed=sum(item.failed for item in queries),
    )


class RetrieveConceptEvidenceParams(BaseModel):
    """Inputs to retrieve_concept_evidence."""


class RetrieveConceptEvidence(Step[RetrieveConceptEvidenceParams, EvidenceMapContext]):
    """Retrieve as many of the concept filters' matches as the user chose.

    A concept-only search has no relevance to order by, so this takes the first of
    DESTINY's matches in whatever order it returns them.
    """

    type: ClassVar[str] = "retrieve_concept_evidence"
    Params: ClassVar[builtins.type[BaseModel]] = RetrieveConceptEvidenceParams

    def run(
        self, ctx: EvidenceMapContext, params: RetrieveConceptEvidenceParams
    ) -> dict:
        """Count the filters' matches, ask how many to take, then record their ids."""
        filters = ctx.require_artifact(artifacts.CONCEPT_FILTERS)
        groups, community = filters.groups, filters.community
        concepts: list = [group.concepts for group in groups]
        label = "; ".join(
            f"{group.scheme}: {', '.join(group.labels)}" for group in groups
        )

        def search():
            return search_reference_ids("*", community, concepts=concepts)

        # Count before asking, but only the first time: a resume has its answer.
        found = None
        if CHOOSE_CONCEPT_AMOUNT not in ctx.get_answers([CHOOSE_CONCEPT_AMOUNT]):
            found = search()
        total = found.total.count if found else 0
        (choice,) = ctx.ask(
            CHOOSE_CONCEPT_AMOUNT,
            AskSpec(
                type="amounts",
                prompt="How many of the references these concepts match should go "
                "forward to screening? They come in no particular order.",
                options=[
                    {
                        "id": "filters",
                        "label": label,
                        "value": {
                            "label": label,
                            "total": total,
                            "amount": min(total, MAX_RETRIEVABLE),
                        },
                    }
                ],
                constraints={
                    "min": 1,
                    "max": 1,
                    "match": "label",
                    "max_amount": MAX_RETRIEVABLE,
                },
            ),
        )

        ctx.progress(0, 1, note=RETRIEVING)
        found = found or search()
        ids = found.reference_ids[: choice["amount"]]
        retrieved = _record(
            ctx,
            ids,
            {
                "mode": TAXONOMY_MODE,
                "community": community.value,
                "filters": [
                    {"scheme": group.scheme, "labels": group.labels} for group in groups
                ],
                "total": found.total.count,
                "amount": len(ids),
            },
        )
        ctx.progress(1, 1, note="retrieved")
        return {
            "filter_groups": len(groups),
            "total": found.total.count,
            "references": len(retrieved),
        }
