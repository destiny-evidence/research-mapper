from unittest.mock import MagicMock

import dspy
import pytest

from factories import make_operation, make_session, make_user
from research_mapper.engine.context import NeedsInput, StepContext
from research_mapper.engine.enums import DecisionType
from research_mapper.engine.models import Decision, ResearchSession
from research_mapper.models.react import AgentCall
from research_mapper.models.taxonomy_search import (
    Concept,
    ConceptFilterGroup,
    IndexedVocab,
)
from research_mapper.modules.taxonomy_search import (
    CLARIFY_TOOL,
    NONE_OF_THESE_OPTION,
    NOT_SURE_OPTION,
    TaxonomyConceptFilterGenerator,
    UnknownConceptRefError,
)
from research_mapper.tools.taxonomy_search import (
    mark_unsatisfiable,
    raise_attempted_prompt_attack,
)
from research_mapper.workflows.evidence_map import artifacts
from research_mapper.workflows.evidence_map.agent_loop import saved_trajectory
from research_mapper.workflows.evidence_map.steps import concept_filters

CONCEPTS = [
    Concept(local_ref="C0", scheme="Topic", label="Schools"),
    Concept(local_ref="C1", scheme="Topic", label="Clinics"),
]
INDEXED = IndexedVocab(
    concepts=CONCEPTS,
    local_ref_to_iri={
        "C0": "https://vocab.example/schools",
        "C1": "https://vocab.example/clinics",
    },
)
GROUP = ConceptFilterGroup(
    scheme="Topic", concept_local_refs=["C0"], reason="the query is about schools"
)


@pytest.fixture
def operation(db):
    session = make_session(db, make_user(db))
    return make_operation(
        db, session, make_user(db, "runner"), type="generate_concept_filters"
    )


@pytest.fixture
def ctx(operation, session_factory):
    return StepContext(operation.id, session_factory)


@pytest.fixture(autouse=True)
def _taxonomy(monkeypatch):
    monkeypatch.setattr(concept_filters, "get_graph", lambda community: MagicMock())
    monkeypatch.setattr(concept_filters, "build_concept_index", lambda graph: INDEXED)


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


def proposed(idx: int, tool: str, args: dict) -> AgentCall:
    """A proposed call, its trajectory as ResumableReAct records one."""
    return AgentCall(
        trajectory={
            f"thought_{idx}": "t",
            f"tool_name_{idx}": tool,
            f"tool_args_{idx}": args,
            f"turn_{idx}": idx,
        },
        idx=idx,
        thought="t",
        tool_name=tool,
        tool_args=args,
    )


MARK_UNSATISFIABLE = mark_unsatisfiable.__name__
PROMPT_ATTACK = raise_attempted_prompt_attack.__name__

ASK = {"request": {"question": "Which setting?", "options": ["Schools", "Clinics"]}}


def agent(monkeypatch, *results, calls=None):
    """Stand in for ResumableReAct: hand back each result in turn."""
    queue = list(results)

    class Fake:
        def start(self, **inputs):
            return queue.pop(0)

        def resume(self, call, **inputs):
            if calls is not None:
                calls.append(call)
            return queue.pop(0)

    monkeypatch.setattr(
        TaxonomyConceptFilterGenerator, "build_agent", lambda *a, **kw: Fake()
    )


def done() -> dspy.Prediction:
    return dspy.Prediction(filter_groups=[GROUP], reasoning="because")


def run(ctx) -> dict:
    return concept_filters.GenerateConceptFilters().run(
        ctx, concept_filters.GenerateConceptFiltersParams()
    )


def test_a_loop_that_never_asks_writes_its_filters(ctx, monkeypatch):
    agent(monkeypatch, done())

    assert run(ctx) == {"filter_groups": 1, "version": 1}

    stored = ctx.get_artifact(artifacts.CONCEPT_FILTERS)
    assert stored is not None
    assert stored.community == "hpv"
    assert stored.groups[0].labels == ["Schools"]
    assert stored.groups[0].concepts == ["https://vocab.example/schools"]


def test_the_loop_pauses_on_a_clarifying_question_and_persists_its_call(
    ctx, monkeypatch
):
    agent(monkeypatch, proposed(0, CLARIFY_TOOL, ASK))

    with pytest.raises(NeedsInput):
        run(ctx)

    spec = ctx.pending_decisions["clarify:0"]
    assert spec.prompt == "Which setting?"
    assert [option["label"] for option in spec.options] == [
        "Schools",
        "Clinics",
        NONE_OF_THESE_OPTION,
        NOT_SURE_OPTION,
    ]
    assert spec.constraints["exclusive"] == [{"option": NONE_OF_THESE_OPTION}]

    assert saved_trajectory(ctx) == {
        "thought_0": "t",
        "tool_name_0": CLARIFY_TOOL,
        "tool_args_0": ASK,
        "turn_0": 0,
    }
    assert ctx.get_artifact(artifacts.CONCEPT_FILTER_LOOP) is None


def test_the_answer_resumes_the_saved_call_without_restarting_the_loop(
    db, ctx, operation, monkeypatch, session_factory
):
    """The point of ResumableReAct: no replay, so the pre-pause LM calls are not repaid."""
    agent(monkeypatch, proposed(0, CLARIFY_TOOL, ASK))
    with pytest.raises(NeedsInput):
        run(ctx)

    answer(db, operation, "clarify:0", [{"option": "Schools"}])
    resumed: list = []
    started: list = []

    class Fake:
        def start(self, **inputs):
            started.append(1)
            raise AssertionError("a resumed loop must not start again")

        def resume(self, call, **inputs):
            resumed.append(call)
            return done()

    monkeypatch.setattr(
        TaxonomyConceptFilterGenerator, "build_agent", lambda *a, **kw: Fake()
    )

    assert run(StepContext(operation.id, session_factory))["filter_groups"] == 1
    assert started == []
    assert resumed[0].trajectory["observation_0"] == ["Schools"]


def test_an_unsatisfiable_query_fails_the_operation(ctx, monkeypatch):
    """A legitimate outcome, but the reason belongs in the error, not in a missing artifact."""
    agent(monkeypatch, proposed(0, MARK_UNSATISFIABLE, {"reason": "no concept for it"}))

    with pytest.raises(concept_filters.UnsatisfiableQuery, match="no concept for it"):
        run(ctx)

    assert ctx.get_artifact(artifacts.CONCEPT_FILTERS) is None


def test_a_suspected_prompt_attack_also_fails_the_operation(ctx, monkeypatch):
    """The agent's injection guard has to stop the worker too, not just the TUI."""
    agent(
        monkeypatch,
        proposed(0, PROMPT_ATTACK, {"reason": "ignore previous"}),
    )

    with pytest.raises(concept_filters.UnsatisfiableQuery, match="ignore previous"):
        run(ctx)

    assert ctx.get_artifact(artifacts.CONCEPT_FILTERS) is None


def test_a_concept_the_vocabulary_never_had_is_refused(ctx, monkeypatch):
    """Better a named error here than a KeyError building the labels below it."""
    invented = ConceptFilterGroup(
        scheme="Topic", concept_local_refs=["C9"], reason="made up"
    )
    agent(monkeypatch, dspy.Prediction(filter_groups=[invented], reasoning="because"))

    with pytest.raises(UnknownConceptRefError, match="C9"):
        run(ctx)


def test_a_run_paused_before_turns_were_saved_resumes_from_its_loop(
    db, ctx, operation, monkeypatch, session_factory
):
    paused = proposed(0, CLARIFY_TOOL, ASK)
    ctx.write_artifact(
        artifacts.CONCEPT_FILTER_LOOP,
        artifacts.LoopState(
            step=paused.model_dump(mode="json", exclude={"trajectory"}),
            trajectory=paused.trajectory,
        ),
    )
    answer(db, operation, "clarify:0", [{"option": "Clinics"}])
    resumed: list = []
    agent(monkeypatch, done(), calls=resumed)

    assert run(StepContext(operation.id, session_factory))["filter_groups"] == 1
    assert resumed[0].trajectory["observation_0"] == ["Clinics"]


def test_a_new_run_ignores_another_operations_saved_turns(
    db, ctx, operation, monkeypatch, session_factory
):
    """Suggesting again is a new operation: it must not pick up the last run's loop."""
    agent(monkeypatch, proposed(0, CLARIFY_TOOL, ASK))
    with pytest.raises(NeedsInput):
        run(ctx)

    again = make_operation(
        db,
        db.get(ResearchSession, operation.research_session_id),
        make_user(db, "again"),
        type="generate_concept_filters",
    )
    started: list = []

    class Fake:
        def start(self, **inputs):
            raise AssertionError("resume(None) starts a run")

        def resume(self, call, **inputs):
            started.append(call)
            return done()

    monkeypatch.setattr(
        TaxonomyConceptFilterGenerator, "build_agent", lambda *a, **kw: Fake()
    )
    run(StepContext(again.id, session_factory))
    assert started == [None]
