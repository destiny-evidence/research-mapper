"""Turning the question into taxonomy filters."""

import builtins
from typing import ClassVar, Protocol

from pydantic import BaseModel

from research_mapper.engine.context import StepContext
from research_mapper.engine.registry import Step
from research_mapper.engine.views import AskSpec
from research_mapper.models.common import UserQuery
from research_mapper.models.react import AgentCall
from research_mapper.models.taxonomy_search import (
    ClarificationOptions,
    ConceptFilterGroup,
)
from research_mapper.modules.taxonomy_search import (
    NONE_OF_THESE_OPTION,
    SENTINEL_OPTIONS,
    TaxonomyConceptFilterGenerator,
)
from research_mapper.taxonomy import (
    RepoCommunity,
    build_concept_index,
    get_graph,
    require_taxonomy,
)
from research_mapper.workflows.evidence_map import artifacts
from research_mapper.workflows.evidence_map.agent_loop import AgentLoop


class ConceptFilterResult(Protocol):
    """What the concept-filter agent puts on its final Prediction."""

    filter_groups: list[ConceptFilterGroup]
    reasoning: str


class UnsatisfiableQuery(Exception):
    """The taxonomy cannot express what the user asked for."""


class GenerateConceptFiltersParams(BaseModel):
    """Inputs to generate_concept_filters."""


class GenerateConceptFilters(Step[GenerateConceptFiltersParams, StepContext]):
    """Drive the concept-filter agent, pausing whenever it asks the user something."""

    type: ClassVar[str] = "generate_concept_filters"
    Params: ClassVar[builtins.type[BaseModel]] = GenerateConceptFiltersParams

    def run(self, ctx: StepContext, params: GenerateConceptFiltersParams) -> dict:
        """Run the agent to a set of concept filters, resolved to IRIs."""
        community = require_taxonomy(RepoCommunity(ctx.research_session.community))
        graph = get_graph(community)
        indexed = build_concept_index(graph)
        generator = TaxonomyConceptFilterGenerator()
        user_query = UserQuery(query=ctx.research_session.question)

        def advance(call: AgentCall | None) -> AgentCall | ConceptFilterResult:
            # can_ask=True: this generator has no self.ui (nothing to block
            # on), but the worker still needs ask_for_clarification available
            # as a tool — it just answers it via ctx.ask() below instead.
            return generator.resume(
                call, user_query=user_query, indexed=indexed, graph=graph, can_ask=True
            )

        loop = AgentLoop(ctx, advance)

        def on_call(call: AgentCall) -> AgentCall:
            outcome = generator.classify_call(call)
            if isinstance(outcome, str):
                raise UnsatisfiableQuery(outcome)
            if isinstance(outcome, ClarificationOptions):
                # Saved before pausing, so the answer resumes this very call.
                loop.save(call.trajectory)
                answer = ctx.ask(f"clarify:{call.idx}", _spec(outcome))
                return call.with_observation([a["option"] for a in answer])
            return call

        # Runs paused before turns were saved one at a time resume from their loop.
        paused = ctx.operation_artifacts(artifacts.CONCEPT_FILTER_LOOP)
        start = (
            AgentCall.model_validate(
                {**paused[-1].step, "trajectory": paused[-1].trajectory}
            )
            if paused
            else None
        )
        result = loop.run(on_call, start=start)

        filters: ConceptFilterResult = result
        label_by_ref = {
            concept.local_ref: concept.label for concept in indexed.concepts
        }
        groups = [
            artifacts.ConceptFilter(
                scheme=group.scheme,
                concept_local_refs=group.concept_local_refs,
                reason=group.reason,
                labels=[label_by_ref[ref] for ref in group.concept_local_refs],
                concepts=indexed.resolve(group.concept_local_refs),
            )
            for group in filters.filter_groups
        ]
        version = ctx.write_artifact(
            artifacts.CONCEPT_FILTERS,
            artifacts.ConceptFilters(
                community=community, groups=groups, reasoning=filters.reasoning
            ),
        )
        return {"filter_groups": len(groups), "version": version}


def _spec(request: ClarificationOptions) -> AskSpec:
    """The agent's own clarifying question, as a decision."""
    options = [*request.options, *SENTINEL_OPTIONS]
    return AskSpec(
        type="select_many",
        prompt=request.question,
        options=[
            {"id": str(i), "label": option, "value": {"option": option}}
            for i, option in enumerate(options)
        ],
        constraints={"min": 1, "exclusive": [{"option": NONE_OF_THESE_OPTION}]},
    )
