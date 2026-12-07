"""Reading an agent's trajectory as turns a person can follow."""

from research_mapper.models.common import EvidencePage, RetrievalPageResult
from research_mapper.modules.react import (
    NOT_RUN,
    error_message,
    describe_call,
    resume_point,
    shorten,
    trace_of,
)
from research_mapper.modules.sparse_search import describe_query_call
from research_mapper.modules.taxonomy_search import describe_concept_call

TRAJECTORY = {
    "thought_0": "**Planning** I'll try two queries.",
    "tool_name_0": "run_query",
    "tool_args_0": {"query": "hpv AND uptake"},
    "turn_0": 0,
    "observation_0": RetrievalPageResult.from_page(
        EvidencePage(evidence=[], total_count=37_412, is_total_lower_bound=False)
    ).model_dump(mode="json"),
    "thought_1": "**Planning** I'll try two queries.",
    "tool_name_1": "run_query",
    "tool_args_1": {"query": "hpv AND (", "page": 2},
    "turn_1": 0,
    "observation_1": "Execution error in run_query: unbalanced parenthesis",
    "error_1": True,
    "thought_2": "Narrowing.",
    "tool_name_2": "run_query",
    "tool_args_2": {"query": "hpv AND refusal"},
    "turn_2": 1,
}


def test_calls_are_grouped_by_the_turn_that_made_them():
    turns = trace_of(TRAJECTORY, describe_query_call)

    assert [turn.turn for turn in turns] == [0, 1]
    assert turns[0].thought == "**Planning** I'll try two queries."
    assert [len(turn.calls) for turn in turns] == [2, 1]


def test_a_call_reads_as_its_query_and_what_it_matched():
    first = trace_of(TRAJECTORY, describe_query_call)[0].calls[0]

    assert first.summary == "Ran hpv AND uptake"
    assert first.outcome == "37,412 matches, the first 10,000 retrievable"
    assert first.failed is False


def test_a_failed_call_says_why():
    failed = trace_of(TRAJECTORY, describe_query_call)[0].calls[1]

    assert failed.summary == "Ran hpv AND ( (page 2)"
    assert failed.failed is True
    assert "unbalanced parenthesis" in failed.outcome


def test_a_call_not_yet_run_has_no_outcome():
    running = trace_of(TRAJECTORY, describe_query_call)[1].calls[0]

    assert running.summary == "Ran hpv AND refusal"
    assert running.outcome is None


def test_submitting_reads_as_what_was_suggested():
    trajectory = {
        "tool_name_0": "submit",
        "tool_args_0": {"search_queries": [{}, {}, {}]},
        "observation_0": "Submitted.",
    }

    (call,) = trace_of(trajectory, describe_query_call)[0].calls
    assert call.summary == "Suggested 3 search queries"


def test_a_trajectory_saved_before_turns_were_recorded_has_a_turn_per_call():
    trajectory = {
        "thought_0": "a",
        "tool_name_0": "x",
        "observation_0": 1,
        "thought_1": "b",
        "tool_name_1": "y",
    }

    assert [turn.thought for turn in trace_of(trajectory)] == ["a", "b"]


def test_a_describer_that_slips_falls_back_to_the_plain_reading():
    def broken(tool, args, observation):
        raise KeyError("nope")

    (turn,) = trace_of({"tool_name_0": "x", "tool_args_0": {"a": 1}}, broken)
    assert turn.calls[0].summary == "x(a=1)"


def test_long_values_are_cut_to_one_line():
    assert shorten("a\n  b") == "a b"
    assert len(shorten("x" * 500)) == 120
    assert shorten("x" * 500).endswith("…")
    summary, outcome = describe_call("tool", {"q": "y" * 200}, "z" * 500)
    assert len(summary) < 80
    assert len(outcome) == 120


def test_concept_calls_name_what_came_back():
    found = [{"label": label} for label in ("Schools", "Clinics", "Homes", "Camps")]

    assert describe_concept_call("lookup_concepts", {"label": "school"}, found) == (
        "Looked up “school”",
        "4 concepts: Schools, Clinics, Homes…",
    )
    assert describe_concept_call("get_narrower", {"local_ref": "C1"}, []) == (
        "Looked under concept C1",
        "no concepts",
    )
    asked = describe_concept_call(
        "ask_for_clarification",
        {"request": {"question": "Which setting?", "options": []}},
        ["Schools"],
    )
    assert asked == ("Asked you: Which setting?", "Schools")
    assert describe_concept_call("lookup_concepts", {"label": "x"}, NOT_RUN)[1] == ""


def test_resume_point_is_the_first_call_not_yet_run():
    assert resume_point({}) is None
    assert resume_point(TRAJECTORY).idx == 2


def test_a_failed_call_shows_its_errors_message_not_the_traceback():
    observation = (
        "Execution error in run_query: \nTraceback (most recent call last):\n"
        '  File "/app/research_mapper/modules/react.py", line 165, in _execute\n'
        "    return tool(**call.tool_args), False\n"
        "ValueError: data center*: terms with no operator between them are combined"
        " with OR."
    )
    trajectory = {
        "tool_name_0": "run_query",
        "tool_args_0": {"query": "data center*"},
        "observation_0": observation,
        "error_0": True,
    }

    (call,) = trace_of(trajectory, describe_query_call)[0].calls

    assert call.failed is True
    assert call.outcome == (
        "data center*: terms with no operator between them are combined with OR."
    )
    assert error_message("no traceback here") == "no traceback here"


def test_a_call_carries_what_it_was_made_with_except_the_answer():
    turns = trace_of(TRAJECTORY, describe_query_call)
    assert turns[0].calls[1].args == {"query": "hpv AND (", "page": 2}

    trajectory = {
        "tool_name_0": "submit",
        "tool_args_0": {"search_queries": [{}, {}]},
        "observation_0": "Submitted.",
    }
    (call,) = trace_of(trajectory, describe_query_call)[0].calls
    assert call.args == {}
