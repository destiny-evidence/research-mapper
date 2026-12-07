from typing import Any

from pydantic import BaseModel


class AgentCall(BaseModel):
    """
    One agent-proposed action, not yet executed — the tool hasn't run and no
    observation exists for it yet. The caller inspects (and can log, stream,
    or veto) `tool_name`/`tool_args`, optionally edits `trajectory` (e.g. to
    correct an earlier observation, or roll it back), and then calls
    `resume(call, ...)` to actually run the tool and advance to whatever the
    agent proposes next.

    Built from plain, serializable data (a dict and an int) rather than a
    live suspended frame — the way a Python generator would hold one — so a
    `AgentCall` can be persisted, handed to a different process, and resumed
    arbitrarily later.

    An AgentCall is one tool call, `idx` its index in the run. When the agent proposes
    several calls in one turn, each is its own AgentCall, in order, sharing the turn's
    `thought`; the trajectory's `turn_{idx}` records which turn each came from.
    """

    model_config = {"arbitrary_types_allowed": True}

    trajectory: dict[str, Any]
    idx: int
    thought: str
    tool_name: str
    tool_args: dict[str, Any]

    def with_observation(self, observation: Any) -> "AgentCall":
        """
        Returns a copy of this AgentCall with `observation` already supplied for its own
        not-yet-executed tool call, resume() sees it and uses it instead of actually
        calling the tool. This is how a caller answers on a tool's behalf (e.g. a
        clarifying question only a human can answer) without the tool itself needing
        any caller-specific state or wiring.
        """
        return self.model_copy(
            update={
                "trajectory": {
                    **self.trajectory,
                    f"observation_{self.idx}": observation,
                }
            }
        )


class TraceCall(BaseModel):
    """One tool call an agent made, described for a person to read."""

    # The call's index in the run, as in a clarifying question's key.
    index: int
    tool: str
    # What the call was made with, e.g. the query run; empty for the final answer.
    args: dict[str, Any] = {}
    summary: str
    # None while the call is still running.
    outcome: str | None = None
    failed: bool = False


class TraceTurn(BaseModel):
    """One model turn: what it thought, and the calls it made. A turn can include multiple calls."""

    turn: int
    thought: str = ""
    calls: list[TraceCall] = []
