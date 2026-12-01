"""Driving an agent from a call, saving each turn's additions as they come."""

import dspy
import pytest

from research_mapper.models.react import AgentCall
from research_mapper.modules.react import resume_point
from research_mapper.workflows.evidence_map import artifacts
from research_mapper.workflows.evidence_map.agent_loop import AgentLoop, merged

# Two turns: the first makes two calls, the second one.
PLAN = [("search", 0), ("search", 0), ("read", 1)]


class Ctx:
    """The two things AgentLoop asks of a StepContext, kept in memory."""

    def __init__(self, parts=None):
        self.parts: list[artifacts.AgentTurn] = list(parts or [])

    def operation_artifacts(self, spec):
        assert spec is artifacts.AGENT_TURN
        return list(self.parts)

    def write_artifact(self, spec, payload):
        assert spec is artifacts.AGENT_TURN
        # As stored: through JSON, as the database would hand it back.
        self.parts.append(
            artifacts.AgentTurn.model_validate(payload.model_dump(mode="json"))
        )
        return len(self.parts)


def propose(trajectory, idx):
    """The model proposing the turn call `idx` belongs to, all its calls at once."""
    turn = PLAN[idx][1]
    for i, (tool, call_turn) in enumerate(PLAN):
        if call_turn == turn:
            trajectory |= {
                f"thought_{i}": f"thinking {turn}",
                f"tool_name_{i}": tool,
                f"tool_args_{i}": {"q": i},
                f"turn_{i}": turn,
            }


class Agent:
    """Stands in for ResumableReAct.resume: runs a call, proposing turns as it goes."""

    def __init__(self):
        self.ran: list[int] = []
        self.model_turns = 0

    def __call__(self, call):
        trajectory = dict(call.trajectory) if call else {}
        if call is None:
            self.model_turns += 1
            propose(trajectory, 0)
            return at(trajectory, 0)
        if f"observation_{call.idx}" not in trajectory:
            self.ran.append(call.idx)
            trajectory[f"observation_{call.idx}"] = {"hits": call.idx}
        following = call.idx + 1
        if following == len(PLAN):
            return dspy.Prediction(answer="done", trajectory=trajectory)
        if f"tool_name_{following}" not in trajectory:
            self.model_turns += 1
            propose(trajectory, following)
        return at(trajectory, following)


def at(trajectory, idx):
    return AgentCall(
        trajectory=trajectory,
        idx=idx,
        thought=trajectory[f"thought_{idx}"],
        tool_name=trajectory[f"tool_name_{idx}"],
        tool_args=trajectory[f"tool_args_{idx}"],
    )


def test_saves_each_turn_when_proposed_and_once_at_the_end():
    ctx, agent = Ctx(), Agent()

    result = AgentLoop(ctx, agent).run()

    assert result.answer == "done"
    # Turn 0 proposed, turn 1 proposed (with turn 0's results), the end.
    assert len(ctx.parts) == 3
    assert set(ctx.parts[0].entries) == {
        f"{key}_{i}"
        for i in (0, 1)
        for key in ("thought", "tool_name", "tool_args", "turn")
    }
    assert set(ctx.parts[1].entries) == {
        "observation_0",
        "observation_1",
        *(f"{key}_2" for key in ("thought", "tool_name", "tool_args", "turn")),
    }
    assert set(ctx.parts[2].entries) == {"observation_2"}


def test_the_parts_add_up_to_the_trajectory_with_nothing_saved_twice():
    ctx, agent = Ctx(), Agent()

    result = AgentLoop(ctx, agent).run()

    keys = [key for part in ctx.parts for key in part.entries]
    assert len(keys) == len(set(keys))
    assert merged(ctx.parts) == result.trajectory


def test_a_rerun_carries_on_from_the_last_saved_turn():
    first = Agent()
    ctx = Ctx()

    def dies_after_turn_0(call):
        if call is not None and call.idx == 1:
            raise RuntimeError("the worker went away")
        return first(call)

    with pytest.raises(RuntimeError):
        AgentLoop(ctx, dies_after_turn_0).run()
    assert first.ran == [0]

    again = Agent()
    result = AgentLoop(ctx, again).run()

    assert result.answer == "done"
    # Call 0 had run but its result was never saved, so only it is run again.
    assert again.ran == [0, 1, 2]
    assert again.model_turns == 1, "turn 0 isn't asked of the model again"
    assert merged(ctx.parts) == result.trajectory


def test_a_finished_run_resumes_to_its_answer_without_the_model():
    ctx, agent = Ctx(), Agent()
    AgentLoop(ctx, agent).run()

    trajectory = merged(ctx.parts)
    trajectory |= {"tool_name_3": "submit", "tool_args_3": {}, "observation_3": "x"}
    call = resume_point(trajectory)

    assert call.idx == 3
    assert "observation_3" not in call.trajectory, "submit runs again for its outputs"


def test_the_hook_sees_each_call_before_it_runs_and_can_answer_it():
    ctx, agent = Ctx(), Agent()
    seen = []

    def on_call(call):
        seen.append(call.idx)
        if call.idx == 1:
            return call.model_copy(
                update={"trajectory": {**call.trajectory, "observation_1": "asked"}}
            )
        return call

    result = AgentLoop(ctx, agent).run(on_call)

    assert seen == [0, 1, 2]
    assert agent.ran == [0, 2], "an answered call isn't run"
    assert result.trajectory["observation_1"] == "asked"


def test_a_run_saved_some_other_way_starts_from_where_it_was():
    agent = Agent()
    trajectory: dict = {}
    propose(trajectory, 0)

    result = AgentLoop(Ctx(), agent).run(start=at(trajectory, 0))

    assert result.answer == "done"
    assert agent.model_turns == 1, "only turn 1 is asked of the model"
