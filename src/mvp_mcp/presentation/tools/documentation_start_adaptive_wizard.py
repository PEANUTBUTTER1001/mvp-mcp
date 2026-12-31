"""비대기형 2단계 Adaptive Wizard MCP adapter."""

from __future__ import annotations

import json
from typing import Literal

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import ValidationError

from mvp_mcp.core.exceptions import PipelineError
from mvp_mcp.domain.spec.adaptive_wizard_model import (
    AdaptiveRunStatus,
    AdaptiveWizardQuestion,
    AdaptiveWizardRun,
    AdaptiveWizardSelectionAnswer,
    WritePolicy,
)
from mvp_mcp.domain.spec.adaptive_wizard_policy import prefilled_summary, suggestion_warnings
from mvp_mcp.domain.spec.adaptive_wizard_usecase import (
    OpenAdaptiveDesignWizardUseCase,
    StartAdaptiveWizardUseCase,
)
from mvp_mcp.domain.spec.source_plan_model import SourcePlanOrigin
from mvp_mcp.presentation._safe import safe_tool
from mvp_mcp.presentation.tools._adaptive_wizard_snapshot import adaptive_wizard_snapshot


def register_documentation_start_adaptive_wizard_tool(
    mcp: FastMCP,
    start: StartAdaptiveWizardUseCase,
    design: OpenAdaptiveDesignWizardUseCase,
) -> None:
    """1·2차 질문 schema를 만들고 클라이언트 native UI에 넘긴다."""

    @mcp.tool(
        annotations=ToolAnnotations(
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=False,
            openWorldHint=False,
        ),
    )
    @safe_tool
    def documentation_start_adaptive_wizard(
        phase: Literal["intake", "design"],
        user_request: str = "",
        project_root: str = "",
        request_key: str = "",
        write_policy: WritePolicy | None = None,
        run_id: str = "",
        design_questions: list[AdaptiveWizardQuestion] | None = None,
        design_questions_json: str = "",
        suggested_answers: dict[str, str | list[str] | AdaptiveWizardSelectionAnswer] | None = None,
        source_plan_origin: SourcePlanOrigin | None = None,
        source_plan_path: str = "",
    ) -> str:
        """질문 schema를 반환한다. 브라우저를 열거나 답변을 기다리지 않는다.

        사용자가 `/mvpmcp`·`/mvpmcp:mvpmcp`·`$mvpmcp`를 직접 입력했거나 이 서버의 Prompt를 직접
        선택했을 때만 새로 시작한다. 그런 입력이 없는 일반 요청에는 호출하지 않는다.

        Codex는 `request_user_input`, Claude Code는 `AskUserQuestion`, Gemini CLI는
        `ask_user`로 반환된 질문을 표시한 뒤 `documentation_submit_adaptive_wizard_answers`에
        구조화 답변을 제출한다. `phase="intake"`에는 최초 요청·절대 project_root·request_key가,
        `phase="design"`에는 같은 run_id와 3~10개 맞춤 질문이 필요하다. write_policy를 생략하면
        검증된 문서를 `.mvpmcp/<run 전용 폴더>/`에 자동 반영하는 `safe_auto_apply`가 사용된다.
        `suggested_answers`에는 최초 요청에 명시된 사실만 넣는다(work_type·solution_family·
        primary_surface·app_domain_hint·initial_audience). 선택지 값, 또는 선택지에 없는
        말은 `{"selected": [], "other_text": "날씨"}`·문자열로 넣는다. 적용된 문항은
        `from_request=true`가 되며 묻지 않는다(답을 빼면 서버가 채우고 AI 추정으로 기록).
        응답의 `prefilled_summary`를
        첫 질문 앞에 보여 주고, 사용자가 고치면 그 문항 값을 직접 제출한다.
        선택지의 `option_labels`를 사람에게 보여 주고 값(option)으로 제출한다.
        `phase="intake"`에는 `source_plan_origin`이 필수다. 기획안 파일이 있으면 `file`, 대화로
        만든 기획안을 저장했으면 `conversation`과 함께 project_root 안의 `source_plan_path`를
        보낸다. 정한 내용이 거의 없는 한 줄 아이디어만 `none`이다. 서버는 원본을 항목으로 나눠
        보관하고, 처리되지 않은 항목이 있으면 문서 검증을 통과시키지 않는다.
        """

        if phase == "intake":
            if run_id or design_questions is not None or design_questions_json:
                raise PipelineError(
                    "adaptive_wizard",
                    "1차 시작에는 run_id나 2차 질문을 넣을 수 없습니다.",
                    "phase=intake에는 user_request, project_root, request_key와 "
                    "source_plan_origin, 선택적 write_policy만 사용하세요.",
                )
            if source_plan_origin is None:
                raise PipelineError(
                    "source_plan",
                    "문서의 기준이 되는 기획안 원본을 정하지 않았습니다.",
                    "source_plan_origin에 file(기존 기획안), conversation(대화를 정리해 저장한 "
                    "기획안), none(한 줄 아이디어) 중 하나를 넣으세요. 오래된 스킬이면 갱신하세요.",
                )
            result = _serialize_open_questions(
                start(
                    user_request,
                    project_root,
                    request_key,
                    write_policy,
                    suggested_answers,
                    source_plan_origin,
                    source_plan_path,
                ),
                "intake",
            )
            warnings = suggestion_warnings(suggested_answers)
            if not warnings:
                return result
            payload = json.loads(result)
            payload["suggestion_warnings"] = warnings
            return json.dumps(payload, ensure_ascii=False)
        if (
            user_request
            or project_root
            or request_key
            or write_policy is not None
            or suggested_answers
            or source_plan_origin is not None
            or source_plan_path
        ):
            raise PipelineError(
                "adaptive_wizard",
                "2차 설문에는 최초 요청·경로·정책·기획안을 다시 넣을 수 없습니다.",
                "phase=design에는 run_id와 design_questions를 사용하세요.",
            )
        return _serialize_open_questions(
            design(run_id, _resolve_design_questions(design_questions, design_questions_json)),
            "design",
        )


def _resolve_design_questions(
    questions: list[AdaptiveWizardQuestion] | None, legacy_payload: str
) -> list[AdaptiveWizardQuestion]:
    if questions is not None and legacy_payload:
        raise PipelineError(
            "adaptive_wizard",
            "구조화된 design_questions와 design_questions_json을 함께 사용할 수 없습니다.",
            "새 호출에는 design_questions만 사용하세요.",
        )
    if questions is not None:
        return questions
    if not legacy_payload.strip():
        raise PipelineError(
            "adaptive_wizard",
            "2차 맞춤 질문 JSON이 비어 있습니다.",
            "1차 답변과 저장소 분석을 바탕으로 3~10개 질문 정의를 전달하세요.",
        )
    try:
        decoded = json.loads(legacy_payload)
    except json.JSONDecodeError as exc:
        raise PipelineError(
            "adaptive_wizard",
            "2차 맞춤 질문 JSON 형식이 올바르지 않습니다.",
            "새 호출에는 구조화된 design_questions 배열을 사용하세요.",
        ) from exc
    if not isinstance(decoded, list):
        raise PipelineError(
            "adaptive_wizard",
            "2차 맞춤 질문은 JSON 배열이어야 합니다.",
            "3~10개 문항 정의가 든 JSON 배열을 전달하세요.",
        )
    try:
        return [AdaptiveWizardQuestion.model_validate(item) for item in decoded]
    except ValidationError as exc:
        raise PipelineError(
            "adaptive_wizard",
            f"2차 맞춤 질문 정의가 올바르지 않습니다: {exc.errors()[0]['msg']}",
            "각 문항에 안전한 id, label, kind와 선택형 options를 넣으세요.",
        ) from exc


def _serialize_open_questions(run: AdaptiveWizardRun, phase: str) -> str:
    expected_status = (
        AdaptiveRunStatus.INTAKE_OPEN if phase == "intake" else AdaptiveRunStatus.DESIGN_OPEN
    )
    if run.status is not expected_status:
        result = adaptive_wizard_snapshot(run)
        result.update(
            {
                "phase": phase,
                "next_action": "read_existing_run_status",
                "next_instruction": (
                    "질문을 다시 표시하지 말고 저장된 Run 상태와 답변을 사용하세요."
                ),
            }
        )
        return json.dumps(result, ensure_ascii=False)
    questions = run.intake_questions if phase == "intake" else run.design_questions
    summary = prefilled_summary(questions)
    result = adaptive_wizard_snapshot(run)
    result.update(
        {
            "phase": phase,
            "questions": [question.model_dump(mode="json") for question in questions],
            "prefilled_summary": summary,
            "next_action": "ask_client_native_questions",
            "next_instruction": (
                "반환된 질문만 클라이언트 native 질문 UI에 표시한 뒤, 사용자가 확정한 answers를 "
                "documentation_submit_adaptive_wizard_answers에 같은 run_id·phase로 "
                "한 번 제출하세요. "
                + (
                    "from_request=true 문항은 요청에서 확정됐으니 묻지 마세요(답을 빼면 서버가 "
                    "채웁니다). 첫 질문 앞에 prefilled_summary를 한 줄로 보여 주고, 사용자가 "
                    "고치면 그 문항 값을 직접 제출하세요. "
                    if summary
                    else ""
                )
                + "브라우저·URL·추가 제출 확인 메시지를 사용하지 마세요."
            ),
        }
    )
    return json.dumps(result, ensure_ascii=False)
