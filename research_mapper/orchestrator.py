from collections.abc import Sequence
from enum import StrEnum, auto
from itertools import chain
from typing import Any, TypeVar

import dspy

from research_mapper import taxonomy
from research_mapper.models.common import Evidence, UserQuery
from research_mapper.models.mapping import (
    EvidenceMap,
    MappedEvidence,
    MappingDimension,
    MappingDimensionWithSubTopics,
)
from research_mapper.models.screening import ScreeningCriterion
from research_mapper.models.sparse_search import LuceneQuery
from research_mapper.models.taxonomy_search import Concept, ConceptFilterGroup
from research_mapper.modules.screening import CriteriaGenerator, EvidenceScreener
from research_mapper.modules.sparse_search import (
    EvidenceRetriever,
    SparseQueryGenerator,
)
from research_mapper.modules.mapping import (
    DimensionGenerator,
    EvidenceMapper,
    SubtopicGenerator,
)
from research_mapper.modules.taxonomy_mapping import TaxonomySchemeDimensionGenerator
from research_mapper.modules.taxonomy_search import (
    ConceptEvidenceRetriever,
    TaxonomyConceptFilterGenerator,
)
from research_mapper.ui.tui import TerminalUI

MAX_CONCURRENCY = 8

T = TypeVar("T")


class SearchMode(StrEnum):
    SPARSE = auto()
    TAXONOMY = auto()


class MappingMode(StrEnum):
    SUGGESTED = auto()
    TAXONOMY = auto()


_MAPPING_MODE_LABELS = {
    MappingMode.SUGGESTED: "LLM-suggested mapping dimensions",
    MappingMode.TAXONOMY: "Taxonomy scheme mapping dimensions",
}


class UnsatisfiableQueryError(Exception):
    """Raised when the concept-filter-generation agent flags that the user's query
    cannot be expressed with the available taxonomy concepts."""


class NoEvidenceToActOnError(Exception):
    """Raised when a pipeline stage (gather, screen, map) has nothing left to hand off
    to the next stage — e.g. a search returned no results, screening excluded
    everything, or every mapping batch item failed."""


class ResearchMappingOrchestrator:
    """
    The application layer: drives the atomic search, screening, and mapping modules, streaming
    their progress and requesting human review between steps, to search, screen, and map
    evidence/research for a user's query.
    """

    def __init__(self, tui: TerminalUI | None = None) -> None:
        self.tui = tui
        self.search_query_generator = SparseQueryGenerator()
        self.evidence_retriever = EvidenceRetriever()
        self.concept_filter_generator = TaxonomyConceptFilterGenerator(ui=tui)
        self.concept_evidence_retriever = ConceptEvidenceRetriever()
        self.criteria_generator = CriteriaGenerator()
        self.evidence_screener = EvidenceScreener()
        self.dimension_generator = DimensionGenerator()
        self.subtopic_generator = SubtopicGenerator()
        self.evidence_mapper = EvidenceMapper()
        self.taxonomy_scheme_dimension_generator = TaxonomySchemeDimensionGenerator()

    def _drop_batch_failures(
        self, items: Sequence[T], results: Sequence[Any | None], noun_singular: str
    ) -> list[tuple[T, Any]]:
        """
        Pairs each item with its corresponding `dspy.Module.batch()` result, dropping any
        pair whose result is `None` — batch() substitutes `None` for individual examples
        that failed during parallel execution (e.g. a transient API error) rather than
        failing the whole batch, so callers must guard against it.
        :param items: the inputs the batch was run over
        :param results: the batch's results, one per item, possibly containing `None`
            for any item whose processing failed
        :param noun_singular: a singular noun describing the items, for the warning message
        :return: the (item, result) pairs whose result succeeded
        """
        pairs = [
            (item, result) for item, result in zip(items, results) if result is not None
        ]
        failed = len(results) - len(pairs)
        if failed and self.tui:
            noun = noun_singular if failed == 1 else f"{noun_singular}s"
            self.tui.print_info(
                f"[yellow]{failed} {noun} failed to process and will be skipped.[/yellow]"
            )
        return pairs

    def run(
        self,
        user_query: UserQuery,
        search_modes: set[SearchMode] | None = None,
        community: taxonomy.RepoCommunity = taxonomy.RepoCommunity.DESTINY,
    ) -> EvidenceMap:
        """
        Gathers, screens, and maps evidence for relevance to the user's query.
        :param user_query: the user query to map research for
        :param search_modes: which search mode(s) to gather evidence via — sparse
            (Lucene), taxonomy (concept-filter), or both. Defaults to sparse-only.
        :param community: the repository community to search, when using taxonomy search
        :return: an EvidenceMap of the screened, mapped evidence
        """
        evidence = self._gather_all_evidence(user_query, search_modes, community)
        if not evidence:
            msg = "No evidence was retrieved for this query."
            raise NoEvidenceToActOnError(msg)

        filtered_evidence = self._screen_evidence(user_query, evidence)
        if not filtered_evidence:
            msg = "All retrieved evidence was excluded during screening."
            raise NoEvidenceToActOnError(msg)

        # Asked here, immediately before mapping, rather than upfront alongside search
        # mode/community — search or screening may leave nothing to map, at which point
        # this question would have been asked (and answered) for nothing.
        mapping_mode = (
            self._select_mapping_mode()
            if taxonomy.has_taxonomy(community)
            else MappingMode.SUGGESTED
        )
        evidence_map = self._map_evidence(
            user_query, filtered_evidence, mapping_mode, community
        )
        if not evidence_map.mapped_evidence:
            msg = "No evidence could be mapped."
            raise NoEvidenceToActOnError(msg)
        return evidence_map

    def _gather_all_evidence(
        self,
        user_query: UserQuery,
        search_modes: set[SearchMode] | None,
        community: taxonomy.RepoCommunity,
    ) -> list[Evidence]:
        """
        Gathers evidence via each requested search mode, sequentially — taxonomy
        first, then sparse — unioning and deduplicating results across modes.
        :param user_query: the user query to gather evidence for
        :param search_modes: which search mode(s) to use; defaults to sparse-only
        :param community: the repository community to use for taxonomy search
        :return: the deduplicated union of evidence across all requested modes
        """
        search_modes = search_modes or {SearchMode.SPARSE}
        evidence_sets = []
        if SearchMode.TAXONOMY in search_modes:
            try:
                evidence_sets.append(
                    self._gather_evidence_by_concepts(user_query, community)
                )
            except UnsatisfiableQueryError as exc:
                if self.tui:
                    self.tui.print_info(
                        f"[yellow]Taxonomy search couldn't be mapped to the "
                        f"taxonomy ({exc}).[/yellow]"
                    )
        if SearchMode.SPARSE in search_modes:
            evidence_sets.append(
                self._gather_evidence_by_queries(user_query, community)
            )
        evidence = list(set(chain.from_iterable(evidence_sets)))
        if self.tui and len(search_modes) > 1:
            self.tui.print_info(
                f"{len(evidence)} unique piece(s) of evidence after combining search modes."
            )
        return evidence

    def _gather_evidence_by_queries(
        self, user_query: UserQuery, community: taxonomy.RepoCommunity
    ) -> list[Evidence]:
        """
        Generates search queries, validates them by the user, and retrieves evidence for each.
        :param user_query: the user query to gather evidence for
        :param community: the repository community to scope the search to
        :return: a collection of potentially relevant evidence
        """
        search_queries = self._generate_search_queries(user_query, community)
        search_queries = self._filter_search_queries(search_queries)
        evidence = self._retrieve_evidence(user_query, search_queries, community)
        if self.tui:
            self.tui.print_info(
                f"{len(evidence)} pieces of evidence retrieved. Moving onto screening."
            )
        return evidence

    def _generate_search_queries(
        self, user_query: UserQuery, community: taxonomy.RepoCommunity
    ) -> list[LuceneQuery]:
        """
        Generates a set of candidate Lucene queries to search the DESTINY repository with.
        :param user_query: the user's query to generate search queries for
        :param community: the repository community the queries will search
        :return: a collection of Lucene search queries
        """
        if self.tui:
            prediction = self.tui.run_with_status(
                self.search_query_generator,
                "Search queries",
                status="Generating suggested search queries...",
                user_query=user_query,
                community=community,
            )
        else:
            prediction = self.search_query_generator(
                user_query=user_query, community=community
            )
        return prediction.search_queries

    def _filter_search_queries(
        self, search_queries: list[LuceneQuery]
    ) -> list[LuceneQuery]:
        """
        Filters suggested search queries via the user when a UI is available. Accepts all if not.
        :param search_queries: the suggested search queries to be filtered
        :return: the filtered search queries
        """
        if self.tui is None:
            return search_queries
        return self.tui.select_from_list(
            search_queries, title="Suggested search queries"
        )

    def _retrieve_evidence(
        self,
        user_query: UserQuery,
        search_queries: list[LuceneQuery],
        community: taxonomy.RepoCommunity,
    ) -> list[Evidence]:
        """
        Dispatches subagents for each search query to retrieve evidence from the DESTINY
        repository, in parallel.
        :param user_query: the original user query, for context
        :param search_queries: the search queries to retrieve evidence for
        :param community: the repository community to scope the search to
        :return: a set of unique Evidence objects
        """
        if self.tui:
            self.tui.print_info(
                f"Retrieving evidence for {len(search_queries)} search quer"
                f"{'y' if len(search_queries) == 1 else 'ies'}..."
            )
        examples = [
            dspy.Example(
                user_query=user_query, search_query=search_query, community=community
            ).with_inputs("user_query", "search_query", "community")
            for search_query in search_queries
        ]
        results = self.evidence_retriever.batch(examples, num_threads=MAX_CONCURRENCY)
        pairs = self._drop_batch_failures(search_queries, results, "search query")
        if self.tui:
            self.tui.print_reasoning_batch(
                [str(q) for q, _ in pairs], [p.reasoning for _, p in pairs]
            )
        return list(
            set(chain.from_iterable(prediction.evidence for _, prediction in pairs))
        )

    def _generate_concept_filters(
        self, user_query: UserQuery, community: taxonomy.RepoCommunity
    ) -> tuple[list[ConceptFilterGroup], list[str | list[str]]]:
        """
        Fetches a community's taxonomy, generates concept filters relevant to the user's
        query, and resolves them to the concept IRIs the DESTINY search API expects.
        :param user_query: the user's original query to generate concept filters for
        :param community: the repository community to generate concept filters for
        :return: the LLM-facing filter groups, and their concept IRIs resolved (AND'd
            across entries, OR'd within an entry)
        """
        graph = taxonomy.get_graph(community)
        indexed = taxonomy.build_concept_index(graph)
        if self.tui:
            self.tui.print_info(
                "Generating concept filters — you may be asked clarifying questions..."
            )
        prediction = self.concept_filter_generator(
            user_query=user_query, indexed=indexed, graph=graph
        )
        if self.tui:
            self.tui.print_reasoning("Concept filters", prediction.reasoning)
        if prediction.unsatisfiable_reason is not None:
            raise UnsatisfiableQueryError(prediction.unsatisfiable_reason)
        if self.tui:
            label_by_ref = {c.local_ref: c.label for c in indexed.concepts}
            self.tui.print_table(
                prediction.filter_groups,
                label=lambda group: (
                    f"[bold]{group.scheme}[/bold]: "
                    f"{', '.join(label_by_ref[ref] for ref in group.concept_local_refs)}\n"
                    f"[dim]{group.reason}[/dim]"
                ),
                title="Concept filters to apply",
            )
        concepts = [
            indexed.resolve(group.concept_local_refs)
            for group in prediction.filter_groups
        ]
        return prediction.filter_groups, concepts

    def _gather_evidence_by_concepts(
        self, user_query: UserQuery, community: taxonomy.RepoCommunity
    ) -> list[Evidence]:
        """
        Generates concept filters, then dispatches a retrieval subagent to fetch matching
        evidence, without going through Lucene search.
        :param user_query: the user query to gather concept-filtered evidence for
        :param community: the repository community to gather evidence for
        :return: the matching evidence
        """
        filter_groups, concepts = self._generate_concept_filters(user_query, community)
        if self.tui:
            self.tui.print_info(
                "Retrieving evidence for the generated concept filters..."
            )
        prediction = self.concept_evidence_retriever(
            user_query=user_query,
            community=community,
            filter_groups=filter_groups,
            concepts=concepts,
        )
        if self.tui:
            self.tui.print_reasoning("Concept evidence", prediction.reasoning)
            self.tui.print_info(
                f"{len(prediction.evidence)} pieces of evidence retrieved via concept filters."
            )
        return prediction.evidence

    def _screen_evidence(
        self, user_query: UserQuery, evidence: list[Evidence]
    ) -> list[Evidence]:
        """
        Generates screening criteria, validates them by the user, and screens the given evidence
        against them.
        :param user_query: the user query to screen evidence for
        :param evidence: evidence to screen for relevance
        :return: a collection of screened evidence
        """
        screening_criteria = self._generate_screening_criteria(user_query)
        screening_criteria = self._filter_screening_criteria(screening_criteria)
        filtered_evidence = self._run_screening(screening_criteria, evidence)
        if self.tui:
            self.tui.print_info(
                f"{len(evidence) - len(filtered_evidence)} piece(s) of evidence removed during screening. {len(filtered_evidence)} piece(s) of evidence remaining."
            )
        return filtered_evidence

    def _generate_screening_criteria(
        self, user_query: UserQuery
    ) -> list[ScreeningCriterion]:
        """
        Generates a set of inclusion and exclusion screening criteria.
        :param user_query: the original user's query to generate screening criteria for
        :return: a list of ScreeningCriterion objects to consider
        """
        if self.tui:
            prediction = self.tui.run_with_status(
                self.criteria_generator,
                "Screening criteria",
                status="Generating suggested screening criteria...",
                user_query=user_query,
            )
        else:
            prediction = self.criteria_generator(user_query=user_query)
        return prediction.screening_criteria

    def _filter_screening_criteria(
        self, screening_criteria: list[ScreeningCriterion]
    ) -> list[ScreeningCriterion]:
        """
        Filters suggested screening criteria via the user when a UI is available. Accepts all
        criteria if not.
        :param screening_criteria: the suggested screening criteria to be filtered
        :return: a list of filtered screening criteria
        """
        if self.tui is None:
            return screening_criteria
        return self.tui.select_from_list(
            screening_criteria, title="Suggested screening criteria"
        )

    def _run_screening(
        self,
        screening_criteria: list[ScreeningCriterion],
        evidence: list[Evidence],
    ) -> list[Evidence]:
        """
        Screens each piece of evidence against the given screening criteria, in parallel.
        :param screening_criteria: the screening criteria to screen evidence against
        :param evidence: the Evidence objects to be screened
        :return: the collection of evidence to include
        """
        if self.tui:
            self.tui.print_info(f"Screening {len(evidence)} piece(s) of evidence...")
        examples = [
            dspy.Example(
                evidence=piece_of_evidence, screening_criteria=screening_criteria
            ).with_inputs("evidence", "screening_criteria")
            for piece_of_evidence in evidence
        ]
        results = self.evidence_screener.batch(examples, num_threads=MAX_CONCURRENCY)
        pairs = self._drop_batch_failures(evidence, results, "piece of evidence")
        if self.tui:
            self.tui.print_reasoning_batch(
                [str(e) for e, _ in pairs], [p.reasoning for _, p in pairs]
            )
        return [
            piece_of_evidence
            for piece_of_evidence, prediction in pairs
            if prediction.include
        ]

    def _select_mapping_mode(self) -> MappingMode:
        """
        Prompts the user (when a UI is available) to choose how to map the screened
        evidence: along free-form LLM-suggested dimensions, or along the taxonomy's own
        schemes. Accepts the default (SUGGESTED) if not.
        :return: the chosen mapping mode
        """
        if self.tui is None:
            return MappingMode.SUGGESTED
        return self.tui.select_one(
            list(MappingMode),
            label=lambda mode: _MAPPING_MODE_LABELS[mode],
            title="How would you like to map evidence?",
        )

    def _map_evidence(
        self,
        user_query: UserQuery,
        filtered_evidence: list[Evidence],
        mapping_mode: MappingMode,
        community: taxonomy.RepoCommunity,
    ) -> EvidenceMap:
        """
        Maps evidence to an EvidenceMap, via whichever mapping mode was chosen.
        :param user_query: the user query the evidence is being mapped for
        :param filtered_evidence: the screened evidence to map
        :param mapping_mode: whether to map along free-form LLM-suggested dimensions,
            or the taxonomy's own schemes
        :param community: the repository community to draw taxonomy schemes from, when
            mapping via taxonomy schemes
        :return: an EvidenceMap of the screened evidence
        """
        if mapping_mode == MappingMode.TAXONOMY:
            return self._map_evidence_via_taxonomy(
                user_query, filtered_evidence, community
            )
        return self._map_evidence_via_suggested_dimensions(
            user_query, filtered_evidence
        )

    def _map_evidence_via_suggested_dimensions(
        self, user_query: UserQuery, filtered_evidence: list[Evidence]
    ) -> EvidenceMap:
        """
        Generates mapping dimensions and their subtopics, validates them by the user, and maps
        each piece of evidence to a coordinate across those dimensions.
        :param user_query: the user query the evidence is being mapped for
        :param filtered_evidence: the screened evidence to map
        :return: an EvidenceMap of the screened evidence
        """
        suggested_dimensions = self._generate_suggested_dimensions(user_query)
        finalised_dimensions = self._validate_dimensions(suggested_dimensions)
        suggested_subtopics = self._generate_dimension_subtopics(
            user_query, finalised_dimensions
        )
        final_dims_with_subtopics = self._validate_dimension_subtopics(
            suggested_subtopics
        )
        mapping = self._generate_evidence_map(
            user_query, final_dims_with_subtopics, filtered_evidence
        )
        return EvidenceMap(
            mapped_evidence=mapping, dimensions=final_dims_with_subtopics
        )

    def _schemes_represented_in_evidence(
        self,
        evidence: list[Evidence],
        iri_to_concept: dict[str, Concept],
    ) -> set[str]:
        """
        Finds which taxonomy schemes are actually represented among the given
        evidence's known concepts — a scheme with zero representation would be useless
        as a mapping dimension anyway, so candidates are restricted to this set rather
        than every scheme the taxonomy happens to define.
        :param evidence: the evidence to inspect known concepts on
        :param iri_to_concept: every taxonomy concept, keyed by its IRI
        :return: the set of scheme names represented in the evidence
        """
        return {
            iri_to_concept[iri].scheme
            for item in evidence
            for iri in item.known_concepts
            if iri in iri_to_concept
        }

    def _map_evidence_via_taxonomy(
        self,
        user_query: UserQuery,
        filtered_evidence: list[Evidence],
        community: taxonomy.RepoCommunity,
    ) -> EvidenceMap:
        """
        Maps evidence directly from its already-known taxonomy concept annotations,
        along 3 taxonomy schemes chosen from the union of schemes represented in the
        evidence being mapped. No LLM fallback is used for evidence that isn't
        annotated against every chosen scheme — it's dropped and reported instead of
        forcing an LLM guess onto evidence DESTINY never actually coded.
        :param user_query: the user query the evidence is being mapped for
        :param filtered_evidence: the screened evidence to map
        :param community: the repository community to draw taxonomy schemes from
        :return: an EvidenceMap of the evidence that could be mapped
        """
        graph = taxonomy.get_graph(community)
        indexed = taxonomy.build_concept_index(graph)
        iri_to_concept = {
            indexed.local_ref_to_iri[concept.local_ref]: concept
            for concept in indexed.concepts
        }

        available_schemes = self._schemes_represented_in_evidence(
            filtered_evidence, iri_to_concept
        )
        if len(available_schemes) < 3:
            if self.tui:
                self.tui.print_info(
                    "[yellow]Fewer than 3 taxonomy schemes are represented in this "
                    "evidence — falling back to suggested mapping dimensions.[/yellow]"
                )
            return self._map_evidence_via_suggested_dimensions(
                user_query, filtered_evidence
            )

        prediction = self.taxonomy_scheme_dimension_generator(
            user_query=user_query,
            indexed_vocab=indexed,
            available_schemes=sorted(available_schemes),
        )
        dimensions = (
            prediction.dimension1,
            prediction.dimension2,
            prediction.dimension3,
        )
        if self.tui:
            self.tui.print_reasoning("Taxonomy scheme dimensions", prediction.reasoning)
            self.tui.print_table(
                dimensions,
                label=lambda dim: (
                    f"[bold]{dim.name}[/bold] ({len(dim.subtopics)} concepts)"
                ),
                title="Taxonomy scheme mapping dimensions",
            )

        mapped_evidence = []
        dropped_count = 0
        for item in filtered_evidence:
            coordinate: dict[str, list[str]] = {}
            for dim in dimensions:
                matches = list(
                    dict.fromkeys(
                        iri_to_concept[iri].label
                        for iri in item.known_concepts
                        if iri in iri_to_concept
                        and iri_to_concept[iri].scheme == dim.name
                    )
                )
                if not matches:
                    break
                coordinate[dim.name] = matches
            else:
                mapped_evidence.append(
                    MappedEvidence(evidence=item, coordinate=coordinate)
                )
                continue
            dropped_count += 1

        if self.tui:
            self.tui.print_info(
                f"{len(mapped_evidence)} piece(s) of evidence mapped via taxonomy "
                f"schemes; {dropped_count} dropped — not annotated against all of "
                f"the chosen schemes."
            )

        return EvidenceMap(mapped_evidence=mapped_evidence, dimensions=dimensions)

    def _generate_suggested_dimensions(
        self, user_query: UserQuery
    ) -> tuple[MappingDimension, MappingDimension, MappingDimension]:
        """
        Generates 3 suggested dimensions to map evidence across for a user's query.
        :param user_query: the user's original query to generate mapping dimensions for
        :return: the 3 suggested mapping dimensions
        """
        if self.tui:
            prediction = self.tui.run_with_status(
                self.dimension_generator,
                "Mapping dimensions",
                status="Generating suggested mapping dimensions...",
                user_query=user_query,
            )
        else:
            prediction = self.dimension_generator(user_query=user_query)
        return (prediction.dimension1, prediction.dimension2, prediction.dimension3)

    def _validate_dimensions(
        self, dimensions: tuple[MappingDimension, MappingDimension, MappingDimension]
    ) -> tuple[MappingDimension, MappingDimension, MappingDimension]:
        """
        Validates suggested mapping dimensions via the user when a UI is available. Accepts them
        all if not.
        :param dimensions: the suggested mapping dimensions to be validated
        :return: the finalised mapping dimensions
        """
        if self.tui is None:
            return dimensions
        finalised = self.tui.confirm_or_replace(
            dimensions, title="Suggested mapping dimensions", noun="dimensions"
        )
        return tuple(finalised)

    def _generate_dimension_subtopics(
        self,
        user_query: UserQuery,
        dimensions: tuple[MappingDimension, MappingDimension, MappingDimension],
    ) -> tuple[
        MappingDimensionWithSubTopics,
        MappingDimensionWithSubTopics,
        MappingDimensionWithSubTopics,
    ]:
        """
        Generates suggested subtopics for each mapping dimension, in parallel.
        :param user_query: the user's original query for context
        :param dimensions: the mapping dimensions to generate subtopics for
        :return: the mapping dimensions, each upgraded with their suggested subtopics
        """
        if self.tui:
            self.tui.print_info("Generating suggested subtopics for each dimension...")
        examples = [
            dspy.Example(
                user_query=user_query,
                dimension=dim,
                other_dimensions=list(dimensions[:i] + dimensions[i + 1 :]),
            ).with_inputs("user_query", "dimension", "other_dimensions")
            for i, dim in enumerate(dimensions)
        ]
        results = self.subtopic_generator.batch(examples, num_threads=MAX_CONCURRENCY)
        failed_dims = [dim for dim, r in zip(dimensions, results) if r is None]
        if failed_dims:
            names = ", ".join(dim.name for dim in failed_dims)
            msg = f"Failed to generate subtopics for dimension(s): {names}"
            raise RuntimeError(msg)
        if self.tui:
            self.tui.print_reasoning_batch(
                [str(d) for d in dimensions], [p.reasoning for p in results]
            )
        return tuple(
            MappingDimensionWithSubTopics(
                **mapping_dim.model_dump(), subtopics=prediction.subtopics
            )
            for mapping_dim, prediction in zip(dimensions, results)
        )

    def _validate_dimension_subtopics(
        self,
        dimensions: tuple[
            MappingDimensionWithSubTopics,
            MappingDimensionWithSubTopics,
            MappingDimensionWithSubTopics,
        ],
    ) -> tuple[
        MappingDimensionWithSubTopics,
        MappingDimensionWithSubTopics,
        MappingDimensionWithSubTopics,
    ]:
        """
        Validates suggested dimension subtopics via the user when a UI is available. Accepts them
        all if not. Re-prompts for a dimension if the user drops all of its subtopics, since each
        dimension must retain at least one.
        :param dimensions: the mapping dimensions with suggested subtopics to be validated
        :return: the mapping dimensions with finalised subtopics
        """
        if self.tui is None:
            return dimensions
        finalised_dimensions = tuple()
        for dim in dimensions:
            while True:
                finalised_subtopics = self.tui.confirm_or_replace(
                    dim.subtopics,
                    title=f"Suggested subtopics for '{dim.name}' dimension",
                    noun="subtopics",
                    allow_drop=True,
                )
                if finalised_subtopics:
                    break
                self.tui.print_info(
                    f"[red]'{dim.name}' must have at least one subtopic — try again.[/red]"
                )
            finalised_dimensions += (
                MappingDimensionWithSubTopics(
                    **dim.model_dump(exclude={"subtopics"}),
                    subtopics=finalised_subtopics,
                ),
            )
        return finalised_dimensions

    def _generate_evidence_map(
        self,
        user_query: UserQuery,
        dimensions: tuple[
            MappingDimensionWithSubTopics,
            MappingDimensionWithSubTopics,
            MappingDimensionWithSubTopics,
        ],
        evidence: list[Evidence],
    ) -> list[MappedEvidence]:
        """
        Maps each piece of evidence to a coordinate across the provided dimensions and their
        subtopics, in parallel.
        :param user_query: the user's original query for context
        :param dimensions: the finalised mapping dimensions, each with their finalised subtopics
        :param evidence: the Evidence objects to be mapped
        :return: the collection of MappedEvidence objects
        """
        if self.tui:
            self.tui.print_info(
                f"Mapping {len(evidence)} piece(s) of evidence across dimensions..."
            )
        examples = [
            dspy.Example(
                user_query=user_query, evidence=piece_of_evidence, dimensions=dimensions
            ).with_inputs("user_query", "evidence", "dimensions")
            for piece_of_evidence in evidence
        ]
        results = self.evidence_mapper.batch(examples, num_threads=MAX_CONCURRENCY)
        pairs = self._drop_batch_failures(evidence, results, "piece of evidence")
        if self.tui:
            self.tui.print_reasoning_batch(
                [str(e) for e, _ in pairs], [p.reasoning for _, p in pairs]
            )
        dimension_names = [dim.name for dim in dimensions]
        subtopic_fields = (
            "dimension1_subtopic",
            "dimension2_subtopic",
            "dimension3_subtopic",
        )
        return [
            MappedEvidence(
                evidence=piece_of_evidence,
                coordinate=dict(
                    zip(
                        dimension_names,
                        ([getattr(prediction, field)] for field in subtopic_fields),
                    )
                ),
            )
            for piece_of_evidence, prediction in pairs
        ]
