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
    """dspy.ReAct standing in for the model: it runs one query, then suggests."""
    runs: list = []

    def react(signature, tools, max_iters):
        (run_query,) = tools

        def call(**inputs):
            run_query("hpv AND uptake")
            return dspy.Prediction(
                search_queries=react.suggestions, history=dspy.History(messages=[])
            )

        return call

    react.suggestions = []
    monkeypatch.setattr(sparse_search.dspy, "ReAct", react)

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
