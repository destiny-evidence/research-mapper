"""Running a resumable agent inside a workflow step, saving its trajectory a turn at a time."""

from collections.abc import Callable, Iterable
from typing import Any

import dspy
from pydantic_core import to_jsonable_python

from research_mapper.engine.context import StepContext
from research_mapper.models.react import AgentCall
from research_mapper.modules.react import resume_point, turn_of
from research_mapper.workflows.evidence_map import artifacts

# Advance the run by one call: None to start it, else the call to carry on from.
Advance = Callable[[AgentCall | None], AgentCall | dspy.Prediction]


def merged(parts: Iterable[artifacts.AgentTurn]) -> dict[str, Any]:
    """A trajectory from its saved parts, in the order they were saved."""
    trajectory: dict[str, Any] = {}
    for part in parts:
        trajectory.update(part.entries)
    return trajectory


def saved_trajectory(ctx: StepContext) -> dict[str, Any]:
    """This operation's agent trajectory so far."""
    return merged(ctx.operation_artifacts(artifacts.AGENT_TURN))


class AgentLoop:
    """
    Drives a ResumableReAct run from a workflow step, saving what each turn adds.

    Each part saved holds only the trajectory's new or changed entries, so an
    operation's parts add up to its trajectory once over, however many turns it
    takes. They are saved when the model proposes a turn, so its calls show as
    running, and when the run ends. A rerun of the workflow step, after a pause or a
    restart, carries on from the last saved turn rather than starting over.
    """

    def __init__(self, ctx: StepContext, advance: Advance) -> None:
        self._ctx = ctx
        self._advance = advance
        self._written: dict[str, Any] = {}

    def run(
        self,
        on_call: Callable[[AgentCall], AgentCall] | None = None,
        start: AgentCall | None = None,
    ) -> dspy.Prediction:
        """
        Run to the agent's answer. `on_call` sees each call before it runs, and may
        answer it itself (a clarification) by returning it with an observation; it
        may call `save()` first, before it pauses the workflow step. `start` resumes a run
        saved some other way, used when nothing has been saved here yet.
        """
        saved = saved_trajectory(self._ctx)
        self._written = dict(saved)
        result: AgentCall | dspy.Prediction | None = (
            resume_point(saved) if saved else start
        )
        if result is None:
            result = self._advance(None)
        turn = None
        while isinstance(result, AgentCall):
            if turn_of(result.trajectory, result.idx) != turn:
                turn = turn_of(result.trajectory, result.idx)
                self.save(result.trajectory)
            if on_call is not None and f"observation_{result.idx}" not in (
                result.trajectory
            ):
                result = on_call(result)
            result = self._advance(result)
        final = getattr(result, "trajectory", None)
        if isinstance(final, dict):
            self.save(final)
        return result

    def save(self, trajectory: dict[str, Any]) -> None:
        """Write what `trajectory` has gained since the last save, if anything."""
        # Compared as they are stored: a tool's result is a model while the run is
        # live, but plain JSON once read back to resume.
        stored = {key: to_jsonable_python(value) for key, value in trajectory.items()}
        entries = {
            key: value
            for key, value in stored.items()
            if key not in self._written or self._written[key] != value
        }
        if not entries:
            return
        self._ctx.write_artifact(
            artifacts.AGENT_TURN, artifacts.AgentTurn(entries=entries)
        )
        self._written.update(entries)
