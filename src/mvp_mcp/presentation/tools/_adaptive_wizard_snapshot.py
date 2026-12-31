"""Adaptive Wizard Tool이 공유하는 Run snapshot formatter."""

from __future__ import annotations

from mvp_mcp.domain.spec.adaptive_wizard_model import (
    AdaptiveWizardRun,
    AdaptiveWizardSelectionAnswer,
)
from mvp_mcp.domain.spec.guide_contract import (
    ARCHITECTURE_PATH,
    TECH_STACK_EVIDENCE_STATUSES,
    TECH_STACK_MARKDOWN_HEADER,
    TECH_STACK_SECTION,
)
from mvp_mcp.domain.spec.intake_view import scope_advice


def adaptive_wizard_snapshot(run: AdaptiveWizardRun) -> dict[str, object]:
    """공개 Tool 응답에 필요한 영속 Run snapshot을 직렬화 가능한 값으로 만든다."""
    snapshot: dict[str, object] = {
        "run_id": run.id,
        "run_version": run.version,
        "status": run.status.value,
        "project_root": run.project_root,
        "write_policy": run.write_policy.value if run.write_policy is not None else None,
        "user_request": run.user_request,
        "source_plan": (
            {
                "origin": run.source_plan.origin.value,
                "path": run.source_plan.path,
                "sha256": run.source_plan.sha256,
                "item_count": len(run.source_plan.items),
                "recorded_count": len(run.source_coverage),
            }
            if run.source_plan is not None
            else None
        ),
        "intake_questions": [question.model_dump(mode="json") for question in run.intake_questions],
        "intake_answers": (
            _serialize_answers(run.intake_submission.answers) if run.intake_submission else None
        ),
        "design_questions": [question.model_dump(mode="json") for question in run.design_questions],
        "design_answers": (
            _serialize_answers(run.design_submission.answers) if run.design_submission else None
        ),
        "ai_inferred": {
            "intake": run.intake_submission.ai_inferred if run.intake_submission else {},
            "design": run.design_submission.ai_inferred if run.design_submission else {},
        },
        "scope_advice": scope_advice(
            run.design_submission.answers if run.design_submission else None
        ),
        "spec_id": run.spec_id,
        "candidate_root": run.candidate_root,
        "pending_candidate_write": run.pending_candidate_write,
        "candidate_lifecycle": run.candidate_lifecycle.model_dump(mode="json"),
        "candidate_sync_required": run.candidate_sync_required,
        "candidate_sync_base_revision": run.candidate_sync_base_revision,
        "candidate_revision": run.candidate_revision,
        "candidate_profile": (
            run.candidate_profile.value if run.candidate_profile is not None else None
        ),
        "preview_id": run.preview_id,
        "preview_manifest_sha256": run.preview_manifest_sha256,
        "preview_conflicts": run.preview_conflicts,
        "applied_outputs": run.applied_outputs,
        "applied_candidate_cycles": [
            cycle.model_dump(mode="json") for cycle in run.applied_candidate_cycles
        ],
    }
    if run.candidate_root is not None:
        snapshot["technology_stack_table"] = {
            "relative_path": ARCHITECTURE_PATH,
            "section": TECH_STACK_SECTION,
            "markdown_header": TECH_STACK_MARKDOWN_HEADER,
            "allowed_evidence_statuses": list(TECH_STACK_EVIDENCE_STATUSES),
        }
    return snapshot


def _serialize_answers(
    answers: dict[str, str | list[str] | AdaptiveWizardSelectionAnswer],
) -> dict[str, object]:
    return {
        question_id: (
            value.model_dump(mode="json")
            if isinstance(value, AdaptiveWizardSelectionAnswer)
            else value
        )
        for question_id, value in answers.items()
    }
