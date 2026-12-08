from unittest.mock import MagicMock, patch

import dspy
import pytest

from research_mapper.models.common import UserQuery
from research_mapper.models.sparse_search import MAX_RETRIEVABLE, QuerySuggestion
from research_mapper.modules import sparse_search
from research_mapper.modules.sparse_search import SparseQueryGenerator
from research_mapper.taxonomy import RepoCommunity

TOTALS = {"hpv AND uptake": 1500, "hpv": 40_000, "hpv AND refusal": 30}


def suggestion(query, amount, rationale="why"):
    return QuerySuggestion(query=query, amount=amount, rationale=rationale)


@pytest.fixture
def agent(monkeypatch):
    """ResumableReAct standing in for the model: it runs one query, then suggests."""
    runs: list = []

    class React:
        suggestions: list = []

        def __init__(self, signature, tools, max_iters):
            (self.run_query,) = tools

        def resume(self, call, **inputs):
            self.run_query("hpv AND uptake")
            return dspy.Prediction(
                search_queries=React.suggestions, reasoning="", trajectory={}
            )

    react = React
    monkeypatch.setattr(sparse_search, "ResumableReAct", React)

    def search(query, community, page=1):
        runs.append((query.query, page))
        if query.query not in TOTALS:
            raise RuntimeError("400 from DESTINY")
        return MagicMock(evidence=[], total_count=TOTALS[query.query])

    with patch("research_mapper.tools.sparse_search.search_references", search):
        yield react, runs


def generate():
    return SparseQueryGenerator()(
        user_query=UserQuery(query="hpv vaccine uptake"), community=RepoCommunity.HPV
    )


def test_totals_come_from_destiny_not_the_agent(agent):
    react, runs = agent
    react.suggestions = [
        suggestion("hpv AND uptake", 300),
        suggestion("hpv AND refusal", 10),
    ]

    queries = generate().search_queries

    assert [(q.query, q.total, q.amount) for q in queries] == [
        ("hpv AND uptake", 1500, 300),
        ("hpv AND refusal", 30, 10),
    ]
    # The query the agent already ran isn't run again; the one it never ran is.
    assert runs == [("hpv AND uptake", 1), ("hpv AND refusal", 1)]


def test_amounts_are_cut_to_what_a_query_can_reach(agent):
    react, _ = agent
    react.suggestions = [
        suggestion("hpv AND refusal", 500),
        suggestion("hpv", MAX_RETRIEVABLE),
    ]

    queries = generate().search_queries

    assert [(q.amount, q.retrievable) for q in queries] == [
        (30, 30),
        (MAX_RETRIEVABLE, MAX_RETRIEVABLE),
    ]


def test_repeats_and_queries_destiny_refuses_are_dropped(agent):
    react, _ = agent
    react.suggestions = [
        suggestion("hpv AND uptake", 100),
        suggestion("hpv AND uptake", 200),
        suggestion("hpv AND typo", 50),
    ]

    queries = generate().search_queries

    assert [(q.query, q.amount) for q in queries] == [("hpv AND uptake", 100)]


def test_the_rationale_is_kept(agent):
    react, _ = agent
    react.suggestions = [suggestion("hpv AND uptake", 100, "the core of the question")]

    assert generate().search_queries[0].rationale == "the core of the question"


def test_a_resumed_run_takes_totals_from_the_queries_it_already_ran(monkeypatch):
    """A restarted worker mustn't pay DESTINY again for what the saved turns hold."""
    ran = {
        "tool_name_0": "run_query",
        "tool_args_0": {"query": "hpv AND refusal"},
        "turn_0": 0,
        "observation_0": {
            "results": [],
            "total_count": 30,
            "is_total_lower_bound": False,
        },
        "tool_name_1": "submit",
        "tool_args_1": {},
        "turn_1": 1,
    }

    class React:
        def __init__(self, signature, tools, max_iters):
            pass

        def resume(self, call, **inputs):
            return dspy.Prediction(
                search_queries=[suggestion("hpv AND refusal", 10)],
                reasoning="",
                trajectory=call.trajectory,
            )

    monkeypatch.setattr(sparse_search, "ResumableReAct", React)
    call = sparse_search.AgentCall(
        trajectory=ran, idx=1, thought="", tool_name="submit", tool_args={}
    )

    def search(*args, **kwargs):
        raise AssertionError("the saved total should be used")

    with patch("research_mapper.tools.sparse_search.search_references", search):
        result = SparseQueryGenerator().resume(
            call, user_query=UserQuery(query="q"), community=RepoCommunity.HPV
        )

    assert [(q.query, q.total) for q in result.search_queries] == [
        ("hpv AND refusal", 30)
    ]


def test_guidance_names_the_steer_and_what_it_is_relative_to():
    previous = [
        sparse_search.SearchQuery(query="hpv AND uptake", total=1500, amount=300),
        sparse_search.SearchQuery(query="hpv AND refusal"),
    ]

    assert sparse_search.guidance_for(None, previous) == ""
    precise = sparse_search.guidance_for("precision", previous)
    assert precise.startswith("Aim for higher precision")
    assert "- hpv AND uptake (matches 1500, took 300)" in precise
    assert "- hpv AND refusal (matches ?, took ?)" in precise
    assert sparse_search.guidance_for("recall", []) == sparse_search.NUDGES["recall"]


def test_guidance_reaches_the_agent(monkeypatch):
    seen: list = []

    class React:
        def __init__(self, signature, tools, max_iters):
            pass

        def resume(self, call, **inputs):
            seen.append(inputs)
            return dspy.Prediction(search_queries=[], reasoning="", trajectory={})

    monkeypatch.setattr(sparse_search, "ResumableReAct", React)
    SparseQueryGenerator().resume(
        None,
        user_query=UserQuery(query="q"),
        community=RepoCommunity.HPV,
        guidance="Aim for higher recall",
    )

    assert seen[0]["guidance"] == "Aim for higher recall"
