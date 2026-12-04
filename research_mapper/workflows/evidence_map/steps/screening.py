"""Deciding what stays in."""

import builtins
import logging
from typing import ClassVar, Protocol

import dspy
from pydantic import BaseModel

from research_mapper.config import reroll
from research_mapper.engine.registry import Step
from research_mapper.engine.views import AskSpec
from research_mapper.models.common import UserQuery
from research_mapper.models.screening import ScreeningCriterionType
from research_mapper.workflows.evidence_map import artifacts
from research_mapper.workflows.evidence_map.context import EvidenceMapContext
from research_mapper.workflows.evidence_map.enums import SessionReferenceStage
from research_mapper.workflows.evidence_map.fanout import ProgressTracker
from research_mapper.workflows.evidence_map.hydrate import get_evidence
from research_mapper.workflows.evidence_map.pipeline import (
    CriteriaGenerator,
    EvidenceScreener,
)
from research_mapper.workflows.evidence_map.views import ScreeningRow

logger = logging.getLogger(__name__)

SCREENING = "screening evidence"


class NothingToScreen(Exception):
    """Screening was asked to run against a session that gathered no evidence."""


class GenerateScreeningCriteriaParams(BaseModel):
    """Inputs to generate_screening_criteria."""

    regenerate: bool = False


class GenerateScreeningCriteria(
    Step[GenerateScreeningCriteriaParams, EvidenceMapContext]
):
    """Generate a set of inclusion and exclusion screening criteria."""

    type: ClassVar[str] = "generate_screening_criteria"
    Params: ClassVar[builtins.type[BaseModel]] = GenerateScreeningCriteriaParams

    def run(
        self, ctx: EvidenceMapContext, params: GenerateScreeningCriteriaParams
    ) -> dict:
        """Suggest screening criteria, then keep the user's edited set."""

        def generate(seed: int) -> artifacts.ScreeningCriteria:
            with reroll(seed):
                prediction = CriteriaGenerator()(
                    user_query=UserQuery(query=ctx.research_session.question)
                )
            return artifacts.ScreeningCriteria(
                criteria=prediction.screening_criteria, reasoning=prediction.reasoning
            )

        suggested = ctx.get_or_generate_artifact(
            artifacts.SUGGESTED_SCREENING_CRITERIA, generate, params.regenerate
        )

        gathered = ctx.count_references(SessionReferenceStage.GATHERED)
        chosen = ctx.ask(
            "select_criteria",
            AskSpec(
                type="edit_list",
                prompt="Edit the criteria to screen against.",
                options=[
                    {
                        "id": str(i),
                        "label": str(criterion),
                        "value": criterion.model_dump(mode="json"),
                    }
                    for i, criterion in enumerate(suggested.criteria)
                ],
                constraints={
                    "min": 0,
                    # What saving an empty list does: screening is skipped, and every
                    # reference goes on to mapping, so the user sees how many.
                    "empty": f"Include all {gathered:,} references without screening",
                    "allow_new": True,
                    "unique": "description",
                    # Fields the editor offers as a choice rather than as text.
                    "choices": {"criterion_type": list(ScreeningCriterionType)},
                },
            ),
        )

        version = ctx.write_artifact(
            artifacts.SCREENING_CRITERIA,
            artifacts.ScreeningCriteria.model_validate(
                {"criteria": chosen, "reasoning": suggested.reasoning}
            ),
        )
        return {
            "suggested": len(suggested.criteria),
            "selected": len(chosen),
            "version": version,
        }


class ScreeningResult(Protocol):
    """What the screener put on a Prediction.

    EvidenceScreener also sets probability, threshold and model, which are read
    with a default so any module with include and reasoning will do.
    """

    include: bool
    reasoning: str


class ScreenEvidenceParams(BaseModel):
    """Inputs to screen_evidence."""


class ScreenEvidence(Step[ScreenEvidenceParams, EvidenceMapContext]):
    """Screen evidence against the selected screening criteria."""

    type: ClassVar[str] = "screen_evidence"
    Params: ClassVar[builtins.type[BaseModel]] = ScreenEvidenceParams

    def run(self, ctx: EvidenceMapContext, params: ScreenEvidenceParams) -> dict:
        """Screen the evidence, or include all of it if there are no criteria."""
        screening_criteria = ctx.require_artifact(artifacts.SCREENING_CRITERIA).criteria
        criteria_version = ctx.get_artifact_version(artifacts.SCREENING_CRITERIA)
        already_included_references = ctx.count_references(
            SessionReferenceStage.INCLUDED
        )
        already_screened = already_included_references + ctx.count_references(
            SessionReferenceStage.EXCLUDED
        )
        total_references = already_screened + ctx.count_references(
            SessionReferenceStage.GATHERED
        )
        if not total_references:
            msg = "no evidence was retrieved, so there is nothing to screen"
            raise NothingToScreen(msg)

        if not screening_criteria:
            # Nothing to judge against: no lookups, no model calls.
            ctx.include_unscreened(criteria_version or 1)
            return {
                "screened": total_references,
                "included": total_references
                - ctx.count_references(SessionReferenceStage.EXCLUDED),
                "failed": 0,
                "skipped": True,
            }

        tracker = ProgressTracker(
            ctx, total=total_references, note=SCREENING, done=already_screened
        )
        tracker.start()
        included = already_included_references

        def write(screened: list) -> None:
            nonlocal included
            rows: list[ScreeningRow] = []
            for evidence, prediction in screened:
                if prediction is None:
                    logger.warning("screening failed for id %s", evidence.destiny_id)
                    continue
                included += int(prediction.include)
                rows.append(
                    ScreeningRow(
                        destiny_id=evidence.destiny_id,
                        include=prediction.include,
                        reasoning=prediction.reasoning,
                        criteria_version=criteria_version or 1,
                        probability=getattr(prediction, "probability", None),
                        threshold=getattr(prediction, "threshold", None),
                        model=getattr(prediction, "model", None),
                        dedicated=getattr(prediction, "dedicated", None),
                    )
                )
            ctx.set_screening(rows)

        # A batch of rows at a time, each looked up in DESTINY as screening reaches
        # it, so memory holds about a batch whatever the session's size.
        tracker.stream(
            EvidenceScreener(),
            (
                evidence
                for references in ctx.reference_batches(SessionReferenceStage.GATHERED)
                for page in get_evidence([r.destiny_id for r in references])
                for evidence in page.values()
            ),
            lambda evidence: dspy.Example(
                evidence=evidence, screening_criteria=screening_criteria
            ).with_inputs("evidence", "screening_criteria"),
            write,
        )

        return {
            "screened": total_references,
            "included": included,
            "failed": tracker.failed,
        }
