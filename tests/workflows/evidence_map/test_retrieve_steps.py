import uuid
from types import SimpleNamespace

import pytest

from factories import make_operation, make_session, make_user
from research_mapper.engine.context import NeedsInput
from research_mapper.engine.enums import DecisionType
from research_mapper.engine.models import Decision, Operation
from research_mapper.engine.views import Progress
from research_mapper.taxonomy import RepoCommunity
from research_mapper.workflows.evidence_map import artifacts
from research_mapper.workflows.evidence_map.context import EvidenceMapContext
from research_mapper.workflows.evidence_map.models import SessionReference
from research_mapper.workflows.evidence_map.steps import retrieve

IDS = [uuid.uuid4() for _ in range(6)]
UPTAKE = {"query": "hpv AND uptake", "total": 4, "amount": 2, "rationale": "core"}
REFUSAL = {"query": "hpv AND refusal", "total": 3, "amount": 3, "rationale": "flip"}
FILTERS = {
    "community": "esea",
    "groups": [
        {
            "scheme": "topic",
            "concept_local_refs": ["c1"],
            "reason": "relevant",
            "labels": ["Schools"],
            "concepts": ["https://vocab.example/c1"],
        }
    ],
}


@pytest.fixture
def operation(db):
    user = make_user(db)
    return make_operation(db, make_session(db, user), user)


@pytest.fixture
def ctx(operation, session_factory):
    return EvidenceMapContext(operation.id, session_factory)


@pytest.fixture
def restart(operation, session_factory):
    """A fresh context on the same operation, as the worker builds on a resume."""
    return lambda: EvidenceMapContext(operation.id, session_factory)


@pytest.fixture
def destiny(monkeypatch):
    """/search/ids/: each query's ids in result order, and every search made."""
    results = {
        "hpv AND uptake": (IDS[:4], 4),
        "hpv AND refusal": ([IDS[1], IDS[4], IDS[5]], 3),
        "hpv": (IDS, 25_000),
        "*": (IDS[:5], 5),
    }
    searches: list = []

    def search(query, community, concepts=None, sort=None):
        searches.append((query, community, concepts))
        if query not in results:
            raise RuntimeError("DESTINY is down")
        ids, total = results[query]
        return SimpleNamespace(
            reference_ids=list(ids), total=SimpleNamespace(count=total)
        )

    monkeypatch.setattr(retrieve, "search_reference_ids", search)
    return searches


def answer(db, operation, key, value):
    db.add(
        Decision(
            research_session_id=operation.research_session_id,
            operation_id=operation.id,
            type=DecisionType.AMOUNTS,
            key=key,
            prompt="how many",
            answer=value,
        )
    )
    db.commit()


def references(db) -> dict:
    db.expire_all()
    return {row.destiny_id: row for row in db.query(SessionReference)}


def current_progress(db, operation) -> Progress:
    db.expire_all()
    return db.get(Operation, operation.id).progress


def choose(ctx, *queries):
    """The searches and amounts the query step kept."""
    ctx.write_artifact(
        artifacts.SEARCH_QUERIES,
        artifacts.SearchQueries.model_validate(
            {"queries": list(queries), "reasoning": "because"}
        ),
    )


def retrieve_sparse(ctx) -> dict:
    return retrieve.RetrieveSparseEvidence().run(
        ctx, retrieve.RetrieveSparseEvidenceParams()
    )


def test_only_the_first_amount_of_each_querys_ids_are_recorded(
    db, ctx, restart, destiny
):
    choose(ctx, UPTAKE, {**REFUSAL, "amount": 2})

    result = retrieve_sparse(ctx)

    # uptake takes IDS[0:2], refusal IDS[1] and IDS[4]: IDS[1] is found by both.
    assert ctx.pending_decisions == {}, "retrieval asks nothing"
    assert result == {
        "queries": 2,
        "failed": 0,
        "requested": 4,
        "references": 3,
        "duplicates": 1,
        "new": 3,
        "version": 1,
    }
    stored = references(db)
    assert set(stored) == {IDS[0], IDS[1], IDS[4]}
    assert stored[IDS[1]].provenance == [
        {"mode": "sparse", "query": "hpv AND uptake", "total": 4, "amount": 2},
        {"mode": "sparse", "query": "hpv AND refusal", "total": 3, "amount": 2},
    ]
    assert all(community == RepoCommunity.HPV for _, community, _ in destiny), (
        "searches are scoped to the session's community"
    )


def test_the_summary_says_what_each_search_brought_in(ctx, restart, destiny):
    choose(ctx, UPTAKE, {**REFUSAL, "amount": 2})

    retrieve_sparse(ctx)

    summary = restart().get_artifact(artifacts.RETRIEVAL_SUMMARY)
    assert [
        (q.query, q.amount, q.retrieved, q.unique, q.failed) for q in summary.queries
    ] == [
        ("hpv AND uptake", 2, 2, 1, False),
        ("hpv AND refusal", 2, 2, 1, False),
    ]
    assert (summary.requested, summary.retrieved, summary.distinct) == (4, 4, 3)
    assert (summary.duplicates, summary.new, summary.failed) == (1, 3, 0)


def test_amounts_are_cut_to_what_destiny_returns_and_zero_searches_nothing(
    ctx, restart, destiny
):
    mine = {"query": "hpv", "total": 25_000, "amount": 10_000, "rationale": ""}
    choose(ctx, {**UPTAKE, "amount": 0}, mine)

    result = retrieve_sparse(ctx)

    summary = restart().get_artifact(artifacts.RETRIEVAL_SUMMARY)
    assert [(q.query, q.total, q.amount, q.retrieved) for q in summary.queries] == [
        ("hpv AND uptake", 4, 0, 0),
        ("hpv", 25_000, 10_000, len(IDS)),
    ]
    assert [query for query, _, _ in destiny] == ["hpv"]
    assert result["references"] == len(IDS)


def test_references_already_in_the_session_are_not_new(db, ctx, restart, destiny):
    choose(ctx, UPTAKE)
    retrieve_sparse(ctx)

    choose(restart(), UPTAKE, REFUSAL)
    result = retrieve_sparse(restart())

    # IDS[0:2] were there already; refusal adds IDS[4] and IDS[5].
    assert (result["references"], result["new"]) == (4, 2)


def test_a_failed_search_loses_only_its_own_query(db, ctx, operation, destiny):
    choose(ctx, {"query": "malaria", "total": 9, "amount": 9}, UPTAKE)

    result = retrieve_sparse(ctx)

    assert (result["failed"], result["references"]) == (1, 2)
    progress = current_progress(db, operation)
    assert (progress.done, progress.total, progress.failed) == (2, 2, 1)
    summary = ctx.get_artifact(artifacts.RETRIEVAL_SUMMARY)
    assert [q.failed for q in summary.queries] == [True, False]


def test_sparse_retrieval_fails_without_chosen_searches(ctx):
    with pytest.raises(LookupError):
        retrieve_sparse(ctx)


def concept_filters(ctx):
    ctx.write_artifact(
        artifacts.CONCEPT_FILTERS, artifacts.ConceptFilters.model_validate(FILTERS)
    )


def test_concept_retrieval_counts_the_filters_matches_before_asking(ctx, destiny):
    concept_filters(ctx)

    with pytest.raises(NeedsInput):
        retrieve.RetrieveConceptEvidence().run(
            ctx, retrieve.RetrieveConceptEvidenceParams()
        )

    spec = ctx.pending_decisions[retrieve.CHOOSE_CONCEPT_AMOUNT]
    (option,) = spec.options
    assert option["value"] == {"label": "topic: Schools", "total": 5, "amount": 5}
    assert not spec.constraints.get("allow_new")
    assert destiny == [("*", RepoCommunity.ESEA, [["https://vocab.example/c1"]])]


def test_concept_retrieval_records_the_first_amount_of_ids(
    db, ctx, operation, restart, destiny
):
    concept_filters(ctx)
    with pytest.raises(NeedsInput):
        retrieve.RetrieveConceptEvidence().run(
            ctx, retrieve.RetrieveConceptEvidenceParams()
        )
    answer(
        db,
        operation,
        retrieve.CHOOSE_CONCEPT_AMOUNT,
        [{"label": "topic: Schools", "total": 5, "amount": 3}],
    )

    result = retrieve.RetrieveConceptEvidence().run(
        restart(), retrieve.RetrieveConceptEvidenceParams()
    )

    assert result == {"filter_groups": 1, "total": 5, "references": 3}
    stored = references(db)
    assert set(stored) == set(IDS[:3])
    assert stored[IDS[0]].provenance == [
        {
            "mode": "taxonomy",
            "community": "esea",
            "filters": [{"scheme": "topic", "labels": ["Schools"]}],
            "total": 5,
            "amount": 3,
        }
    ]


def test_concept_retrieval_fails_clearly_without_its_filters(ctx):
    with pytest.raises(LookupError, match=artifacts.ArtifactType.CONCEPT_FILTERS):
        retrieve.RetrieveConceptEvidence().run(
            ctx, retrieve.RetrieveConceptEvidenceParams()
        )
