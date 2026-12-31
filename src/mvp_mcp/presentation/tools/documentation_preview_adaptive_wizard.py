"""저장 없는 Adaptive Wizard 미리보기 MCP adapter (Codex Plan 모드 설문용)."""

from __future__ import annotations

import json

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from mvp_mcp.domain.spec.adaptive_wizard_model import (
    AdaptiveWizardQuestion,
    AdaptiveWizardSelectionAnswer,
    WritePolicy,
)
from mvp_mcp.domain.spec.adaptive_wizard_policy import prefilled_summary, suggestion_warnings
from mvp_mcp.domain.spec.adaptive_wizard_usecase import PreviewAdaptiveWizardUseCase
from mvp_mcp.presentation._safe import safe_tool

_PLAN_INSTRUCTION = (
    "이 도구는 아무것도 저장하지 않습니다. Plan 모드에서는 반환된 질문만 native 질문 UI로 묻고, "
    "확정한 user_request·project_root·request_key·source_plan_origin·source_plan_path·"
    "suggested_answers·intake_answers·"
    "design_questions·design_answers를 계획에 JSON 블록 하나로 그대로 적으세요. "
    "계획 실행(기본 모드)에서 documentation_start_adaptive_wizard(phase='intake') → "
    "documentation_submit_adaptive_wizard_answers(phase='intake') → "
    "documentation_start_adaptive_wizard(phase='design') → "
    "documentation_submit_adaptive_wizard_answers(phase='design') → 후보 문서 작성 순서로 "
    "같은 값을 쓰세요."
)


def register_documentation_preview_adaptive_wizard_tool(
    mcp: FastMCP, preview: PreviewAdaptiveWizardUseCase
) -> None:
    """Run을 만들지 않고 1·2차 질문과 답을 실제 규칙으로 검증해 돌려준다."""

    @mcp.tool(
        annotations=ToolAnnotations(
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
    )
    @safe_tool
    def documentation_preview_adaptive_wizard(
        suggested_answers: dict[str, str | list[str] | AdaptiveWizardSelectionAnswer] | None = None,
        intake_answers: dict[str, object] | None = None,
        design_questions: list[AdaptiveWizardQuestion] | None = None,
        design_answers: dict[str, object] | None = None,
        write_policy: WritePolicy | None = None,
    ) -> str:
        """저장 없이 Wizard 질문·답을 미리 검증한다(읽기 전용, Codex Plan 모드용).

        사용자가 `/mvpmcp`·`/mvpmcp:mvpmcp`·`$mvpmcp`를 직접 입력했거나 이 서버의 Prompt를 직접
        선택했을 때만 새로 시작한다. 그런 입력이 없는 일반 요청에는 호출하지 않는다.

        Codex는 질문 UI(`request_user_input`)가 Plan 모드에만 있고 Plan 모드에서는 저장 호출을
        하지 않는다. 그래서 Plan 모드에서 이 도구로 설문을 끝내고, 계획 실행 단계에서 같은 값으로
        시작·제출한다. 인자 형식은 시작·제출 도구와 같다.

        - `intake_answers` 없이: 1차 질문·`prefilled_summary`(시작 도구와 같은 질문).
        - `intake_answers` 포함: 1차 답 검증, `required_design_question_ids`·
          `design_question_guidance`(1차 제출 응답과 같음).
        - `design_questions` 포함: 2차 질문 검증(2차 열기와 같은 규칙), 정규화된 질문 반환.
        - `design_answers` 포함: 2차 답 검증.
        """

        result = preview(
            suggested_answers, intake_answers, design_questions, design_answers, write_policy
        )
        payload: dict[str, object] = {
            "saved": False,
            "intake_questions": [q.model_dump(mode="json") for q in result.intake_questions],
            "prefilled_summary": prefilled_summary(result.intake_questions),
        }
        warnings = suggestion_warnings(suggested_answers)
        if warnings:
            payload["suggestion_warnings"] = warnings
        if result.intake_submission is not None:
            submission = result.intake_submission.model_dump(mode="json")
            payload["intake"] = {
                "valid": True,
                "answers": submission["answers"],
                "ai_inferred": submission["ai_inferred"],
                "required_design_question_ids": result.required_design_question_ids,
                "design_question_guidance": [
                    q.model_dump(mode="json") for q in result.design_question_guidance
                ],
            }
        if result.design_questions is not None:
            payload["design"] = {
                "questions_valid": True,
                "questions": [q.model_dump(mode="json") for q in result.design_questions],
                "answers_valid": result.design_submission is not None,
            }
        payload["next_instruction"] = _PLAN_INSTRUCTION
        return json.dumps(payload, ensure_ascii=False)
