from typing import Any, Protocol, runtime_checkable

import dspy

from research_mapper.models.react import AgentCall


@runtime_checkable
class ResumableModule[T](Protocol):
    """
    Structural contract for a dspy.Module that can be driven a call at a time
    like ResumableReAct itself: AgentCall in, AgentCall-or-Prediction out; whether
    it's a raw ResumableReAct or a higher-level module that composes one
    internally (e.g. TaxonomyConceptFilterGenerator, which builds a fresh
    ResumableReAct per call and layers its own concerns on top). A Protocol
    rather than an ABC: dspy.Module uses its own metaclass (ProgramMeta),
    which conflicts with ABCMeta, so any shared base has to be structural,
    not nominal.

    classify_call() is what makes a wrapping module genuinely reusable
    across callers: it's the one place that knows which of a module's own
    tools are meaningful pause points and what they mean, so every caller
    (a blocking TUI loop, a persist-and-suspend worker loop, or some future
    third caller) dispatches on the same pre-classified outcome instead of
    each re-deriving "what does this tool_name mean" from an AgentCall's raw
    tool_name/tool_args itself, which would let different callers silently
    diverge on what the same module instance's calls mean. `T` is whatever
    union of outcome types a given module's classify_call actually returns
    (e.g. TaxonomyConceptFilterGenerator's is `str | ClarificationOptions`);
    `None` is the one outcome every conforming module agrees on universally:
    "not a pause point, just call resume() again".
    """

    def start(self, **input_args: Any) -> AgentCall | dspy.Prediction: ...
    def resume(
        self, call: AgentCall | None, **input_args: Any
    ) -> AgentCall | dspy.Prediction: ...
    def classify_call(self, call: AgentCall) -> T | None: ...
