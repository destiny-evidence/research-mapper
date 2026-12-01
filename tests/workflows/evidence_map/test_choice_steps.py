"""The query and criteria steps, from the model's output to their artifacts."""

import dspy
import pytest

from factories import make_operation, make_session, make_user
from research_mapper.engine.context import NeedsInput, StepContext
from research_mapper.engine.enums import DecisionType
from research_mapper.engine.models import Decision, ResearchSession, User
from research_mapper.models.screening import ScreeningCriterion
from research_mapper.models.sparse_search import SearchQuery
from research_mapper.taxonomy import RepoCommunity
from research_mapper.workflows.evidence_map import artifacts
from research_mapper.workflows.evidence_map.steps import screening, sparse_query

A = {"query": "hpv AND uptake", "total": 1000, "amount": 200, "rationale": "core"}
B = {"query": "hpv AND refusal", "total": 200, "amount": 100, "rationale": "the flip"}
INCLUDE = {"criterion_type": "inclusion", "description": "peer reviewed"}
EXCLUDE = {"criterion_type": "exclusion", "description": "not english"}


@pytest.fixture
def operation(db):
    user = make_user(db)
    session = make_session(db, user)
    return make_operation(db, session, user, type="enhance_sparse_query")


@pytest.fixture
def ctx(operation, session_factory):
    return StepContext(operation.id, session_factory)


@pytest.fixture
def restart(operation, session_factory):
    """A fresh context on the same operation, as the worker builds on a resume."""
    return lambda: StepContext(operation.id, session_factory)


def answer(db, operation, key, value):
    db.add(
        Decision(
            research_session_id=operation.research_session_id,
            operation_id=operation.id,
            type=DecisionType.SELECT_MANY,
            key=key,
            prompt="pick",
            answer=value,
        )
    )
    db.commit()


def suggest(monkeypatch, module, field, values) -> list:
    """Stand in for the LM, recording each time it is asked."""
    calls: list = []

    def fake_call(self, **kwargs):
        calls.append(kwargs)
        return dspy.Prediction(**{field: values}, reasoning="because")

    monkeypatch.setattr(module, "__call__", fake_call)
    return calls


def suggest_queries(monkeypatch, *queries) -> list:
    """Stand in for the query agent, which the step drives a call at a time."""
    calls: list = []

    def fake_resume(self, step, **kwargs):
        calls.append(kwargs)
        return dspy.Prediction(
            search_queries=[SearchQuery(**q) for q in queries], reasoning="because"
        )

    monkeypatch.setattr(sparse_query.SparseQueryGenerator, "resume", fake_resume)
    return calls


def suggest_criteria(monkeypatch, *criteria) -> list:
    return suggest(
        monkeypatch,
        screening.CriteriaGenerator,
        "screening_criteria",
        [ScreeningCriterion(**c) for c in criteria],
    )


def draft(ctx):
    """Run the query step up to its question."""
    with pytest.raises(NeedsInput):
        sparse_query.EnhanceSparseQuery().run(ctx, sparse_query.SparseQueryParams())


def test_suggested_queries_are_stored_then_offered_with_their_amounts(ctx, monkeypatch):
    calls = suggest_queries(monkeypatch, A, B)

    draft(ctx)

    stored = ctx.get_artifact(artifacts.SUGGESTED_SEARCH_QUERIES)
    assert stored == artifacts.SearchQueries.model_validate(
        {"queries": [A, B], "reasoning": "because"}
    )
    assert calls[0]["community"] == RepoCommunity(ctx.research_session.community)
    spec = ctx.pending_decisions[sparse_query.CHOOSE_AMOUNTS]
    assert spec.type == "amounts"
    assert [option["value"] for option in spec.options] == [A, B]
    assert spec.constraints["allow_new"] is True, "searches can be edited and added"
    assert spec.constraints["max_amount"] == 10_000
    assert ctx.get_artifact(artifacts.SEARCH_QUERIES) is None


def test_the_users_searches_and_amounts_are_kept(
    db, ctx, operation, restart, monkeypatch
):
    """Edited, removed and added searches all land in what retrieval will fetch."""
    suggest_queries(monkeypatch, A, B)
    draft(ctx)
    edited = {**A, "query": "hpv AND (uptake OR coverage)", "total": 1500}
    mine = {"query": "hpv AND schools", "total": 40, "amount": 40, "rationale": ""}
    answer(db, operation, sparse_query.CHOOSE_AMOUNTS, [edited, mine])

    result = sparse_query.EnhanceSparseQuery().run(
        restart(), sparse_query.SparseQueryParams()
    )

    kept = restart().get_artifact(artifacts.SEARCH_QUERIES)
    assert [(q.query, q.total, q.amount) for q in kept.queries] == [
        ("hpv AND (uptake OR coverage)", 1500, 200),
        ("hpv AND schools", 40, 40),
    ]
    assert kept.reasoning == "because"
    assert result == {
        "suggested": 2,
        "chosen": 2,
        "skipped": 0,
        "requested": 240,
        "version": 1,
    }


def test_an_answered_query_that_isnt_lucene_is_skipped(
    db, ctx, operation, restart, monkeypatch
):
    suggest_queries(monkeypatch, A)
    draft(ctx)
    answer(
        db, operation, sparse_query.CHOOSE_AMOUNTS, [A, {"query": "((", "amount": 1}]
    )

    result = sparse_query.EnhanceSparseQuery().run(
        restart(), sparse_query.SparseQueryParams()
    )

    assert (result["chosen"], result["skipped"]) == (1, 1)


def test_running_again_reuses_the_stored_suggestions(ctx, restart, monkeypatch):
    """A retried operation reads what it stored rather than paying for another run."""
    suggest_queries(monkeypatch, A)
    draft(ctx)

    calls = suggest_queries(monkeypatch, B)
    draft(restart())

    assert calls == []
    stored = restart().get_artifact(artifacts.SUGGESTED_SEARCH_QUERIES)
    assert [query.query for query in stored.queries] == [A["query"]]


def test_regenerate_ignores_the_stored_suggestions(
    ctx, operation, db, session_factory, monkeypatch
):
    """Asking again is a new operation, and it starts from the model, not the store."""
    suggest_queries(monkeypatch, A)
    draft(ctx)

    calls = suggest_queries(monkeypatch, B)
    again = make_operation(
        db,
        db.get(ResearchSession, operation.research_session_id),
        db.get(User, operation.created_by_id),
        type="enhance_sparse_query",
        params={"regenerate": True},
    )
    with pytest.raises(NeedsInput):
        sparse_query.EnhanceSparseQuery().run(
            StepContext(again.id, session_factory),
            sparse_query.SparseQueryParams(regenerate=True),
        )

    assert len(calls) == 1
    stored = ctx.get_artifact(artifacts.SUGGESTED_SEARCH_QUERIES)
    assert [query.query for query in stored.queries] == [B["query"]]


def test_screening_criteria_are_suggested_then_narrowed(
    db, ctx, operation, restart, monkeypatch
):
    suggest_criteria(monkeypatch, INCLUDE, EXCLUDE)
    with pytest.raises(NeedsInput):
        screening.GenerateScreeningCriteria().run(
            ctx, screening.GenerateScreeningCriteriaParams()
        )

    spec = ctx.pending_decisions["select_criteria"]
    assert [option["value"] for option in spec.options] == [INCLUDE, EXCLUDE]
    assert spec.options[0]["label"] == "Inclusion - peer reviewed"

    answer(db, operation, "select_criteria", [EXCLUDE])
    result = screening.GenerateScreeningCriteria().run(
        restart(), screening.GenerateScreeningCriteriaParams()
    )

    assert result == {"suggested": 2, "selected": 1, "version": 1}
    chosen = restart().get_artifact(artifacts.SCREENING_CRITERIA)
    assert chosen is not None
    assert [c.model_dump(mode="json") for c in chosen.criteria] == [EXCLUDE]
