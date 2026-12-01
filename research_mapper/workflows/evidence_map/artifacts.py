"""What each of this workflow's artifacts is called and what it holds."""

from enum import StrEnum, auto
from typing import Any

from pydantic import BaseModel

from research_mapper.engine.views import ArtifactSpec, Ordered
from research_mapper.models.common import IRI
from research_mapper.models.mapping import (
    MappingDimension,
    MappingDimensionWithSubTopics,
)
from research_mapper.models.screening import ScreeningCriterion
from research_mapper.models.sparse_search import SearchQuery
from research_mapper.taxonomy import RepoCommunity


DIMENSION_COUNT = 3


class ArtifactType(StrEnum):
    SUGGESTED_SEARCH_QUERIES = auto()
    SEARCH_QUERIES = auto()
    RETRIEVAL_SUMMARY = auto()
    SUGGESTED_SCREENING_CRITERIA = auto()
    SCREENING_CRITERIA = auto()
    SUGGESTED_CONCEPT_FILTERS = auto()
    CONCEPT_FILTERS = auto()
    CONCEPT_FILTER_LOOP = auto()
    AGENT_TURN = auto()
    SUGGESTED_MAP_DIMENSIONS = auto()
    MAP_DIMENSIONS = auto()
    SUGGESTED_DIMENSION_SUBTOPICS = auto()
    DIMENSIONS = auto()


class SearchQueries(BaseModel):
    # Sessions from before queries carried a total and amount read back with neither.
    queries: list[SearchQuery]
    reasoning: str = ""


class QueryRetrieval(BaseModel):
    """What one search brought in."""

    query: str
    total: int | None = None
    amount: int = 0
    # Fewer than amount when DESTINY now matches fewer than when the search was run.
    retrieved: int = 0
    # Retrieved by this search and by none of the others in the same run.
    unique: int = 0
    failed: bool = False


class RetrievalSummary(BaseModel):
    """What a run of the searches brought in, after overlaps were kept once."""

    queries: list[QueryRetrieval]
    requested: int
    retrieved: int
    distinct: int
    duplicates: int
    new: int
    failed: int = 0


class ScreeningCriteria(BaseModel):
    criteria: list[ScreeningCriterion]
    reasoning: str = ""


class ConceptFilter(BaseModel):
    scheme: str
    concept_local_refs: list[str]
    reason: str
    labels: list[str]
    concepts: list[IRI]


class ConceptFilters(BaseModel):
    community: RepoCommunity
    groups: list[ConceptFilter]
    reasoning: str = ""


class LoopState(BaseModel):
    """A paused ResumableReAct run: one proposed AgentCall, ready to resume from.

    Only read now, to resume concept-filter runs paused before AGENT_TURN.
    """

    step: dict[str, Any]
    trajectory: Ordered


class AgentTurn(BaseModel):
    """
    What an agent's trajectory gained since the last part was written: one turn's
    thought and calls, and the observations of calls since run. An operation's parts,
    merged in order, are its whole trajectory.
    """

    entries: Ordered


class MapDimensions(BaseModel):
    dimensions: list[MappingDimension]
    reasoning: str = ""


class Dimensions(BaseModel):
    dimensions: list[MappingDimensionWithSubTopics]
    reasoning: str = ""
    subtopic_reasoning: dict[str, str] = {}


SUGGESTED_SEARCH_QUERIES = ArtifactSpec(
    ArtifactType.SUGGESTED_SEARCH_QUERIES, SearchQueries
)
SEARCH_QUERIES = ArtifactSpec(ArtifactType.SEARCH_QUERIES, SearchQueries)
RETRIEVAL_SUMMARY = ArtifactSpec(ArtifactType.RETRIEVAL_SUMMARY, RetrievalSummary)
SUGGESTED_SCREENING_CRITERIA = ArtifactSpec(
    ArtifactType.SUGGESTED_SCREENING_CRITERIA, ScreeningCriteria
)
SCREENING_CRITERIA = ArtifactSpec(ArtifactType.SCREENING_CRITERIA, ScreeningCriteria)
SUGGESTED_CONCEPT_FILTERS = ArtifactSpec(
    ArtifactType.SUGGESTED_CONCEPT_FILTERS, ConceptFilters
)
CONCEPT_FILTERS = ArtifactSpec(ArtifactType.CONCEPT_FILTERS, ConceptFilters)
CONCEPT_FILTER_LOOP = ArtifactSpec(ArtifactType.CONCEPT_FILTER_LOOP, LoopState)
AGENT_TURN = ArtifactSpec(ArtifactType.AGENT_TURN, AgentTurn)
SUGGESTED_MAP_DIMENSIONS = ArtifactSpec(
    ArtifactType.SUGGESTED_MAP_DIMENSIONS, MapDimensions
)
MAP_DIMENSIONS = ArtifactSpec(ArtifactType.MAP_DIMENSIONS, MapDimensions)
SUGGESTED_DIMENSION_SUBTOPICS = ArtifactSpec(
    ArtifactType.SUGGESTED_DIMENSION_SUBTOPICS, Dimensions
)
DIMENSIONS = ArtifactSpec(ArtifactType.DIMENSIONS, Dimensions)

# Any, not BaseModel: the manifest is heterogeneous, and mypy versions disagree about
# whether ArtifactSpec is covariant in its model. The engine types a spec's name as a
# plain str, so narrow it back to this workflow's vocabulary here.
ARTIFACTS: dict[ArtifactType, ArtifactSpec[Any]] = {
    ArtifactType(spec.name): spec
    for spec in (
        SUGGESTED_SEARCH_QUERIES,
        SEARCH_QUERIES,
        RETRIEVAL_SUMMARY,
        SUGGESTED_SCREENING_CRITERIA,
        SCREENING_CRITERIA,
        SUGGESTED_CONCEPT_FILTERS,
        CONCEPT_FILTERS,
        CONCEPT_FILTER_LOOP,
        AGENT_TURN,
        SUGGESTED_MAP_DIMENSIONS,
        MAP_DIMENSIONS,
        SUGGESTED_DIMENSION_SUBTOPICS,
        DIMENSIONS,
    )
}
