"""Codex Plan 모드용 저장 없는 Wizard 미리보기(documentation_preview_adaptive_wizard) 테스트."""

from __future__ import annotations

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from mcp.shared.memory import create_connected_server_and_client_session

from mvp_mcp.core.exceptions import PipelineError
from mvp_mcp.domain.spec.adaptive_wizard_model import AdaptiveWizardQuestion, WizardQuestionKind
from mvp_mcp.domain.spec.adaptive_wizard_usecase import PreviewAdaptiveWizardUseCase
from mvp_mcp.main import build

NOW = datetime(2026, 11, 17, tzinfo=UTC)
SUGGESTED: dict[str, Any] = {
    "work_type": "new_project",
    "solution_family": ["product_application"],
    "primary_surface": ["android_app"],
    "app_domain_hint": {"selected": [], "other_text": "날씨"},
}
INTAKE: dict[str, Any] = {
    "target_context": "출퇴근 전에 날씨를 확인",
    "pain_points": ["scattered"],
    "pain_detail": "지난 날씨를 볼 수 없다.",
    "desired_change": "지금·지난 날씨를 한 앱에서 본다.",
    "success_signals": ["time"],
    "initial_audience": "known",
    "tech_stack": "ai_recommended",
}


class _Clock:
    def now(self) -> datetime:
        return NOW


def _design_questions(guidance: list[dict[str, Any]]) -> list[dict[str, Any]]:
    questions = []
    for question in guidance:
        if question["id"] == "design_must_features":
            question = {
                **question,
                "options": ["now", "history", "alert"],
                "option_labels": {"now": "현재 날씨", "history": "지난 날씨", "alert": "비 알림"},
            }
        questions.append(question)
    questions.append(
        AdaptiveWizardQuestion(
            id="design_offline",
            label="인터넷이 끊겨도 마지막 날씨를 보여 줄까요?",
            kind=WizardQuestionKind.SELECT,
            options=["yes", "no"],
            option_labels={"yes": "보여 준다", "no": "안 보여 준다"},
        ).model_dump(mode="json")
    )
    return questions


DESIGN_ANSWERS: dict[str, Any] = {
    "design_frequent_user_tasks": "지금 날씨 확인, 지난 날씨 비교",
    "design_must_features": ["now", "history"],
    "design_offline": "yes",
}


def _payload(response: Any) -> dict[str, Any]:
    assert not response.isError, response.content[0].text
    return dict(json.loads(response.content[0].text))


def test_preview_is_read_only_and_matches_real_start_submit_round_trip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MVP_OUTPUT_DIR", str(tmp_path / "out"))
    db = tmp_path / "runs.sqlite3"
    monkeypatch.setenv("MVP_ADAPTIVE_WIZARD_DB_PATH", str(db))

    async def scenario() -> None:
        async with create_connected_server_and_client_session(build()) as client:
            tools = {tool.name: tool for tool in (await client.list_tools()).tools}
            preview_tool = tools["documentation_preview_adaptive_wizard"]
            assert preview_tool.annotations.readOnlyHint and preview_tool.annotations.idempotentHint
            assert len(tools) == 20

            name = "documentation_preview_adaptive_wizard"
            first = _payload(await client.call_tool(name, {"suggested_answers": SUGGESTED}))
            assert first["saved"] is False and first["prefilled_summary"]
            second = _payload(
                await client.call_tool(
                    name, {"suggested_answers": SUGGESTED, "intake_answers": INTAKE}
                )
            )
            design_questions = _design_questions(second["intake"]["design_question_guidance"])
            third = _payload(
                await client.call_tool(
                    name,
                    {
                        "suggested_answers": SUGGESTED,
                        "intake_answers": INTAKE,
                        "design_questions": design_questions,
                        "design_answers": DESIGN_ANSWERS,
                    },
                )
            )
            assert third["design"]["questions_valid"] and third["design"]["answers_valid"]
            # 미리보기만 했으므로 Run이 하나도 없다.
            assert not db.exists() or _run_count(db) == 0

            # 계획 실행 단계: 같은 값으로 실제 시작·제출.
            started = _payload(
                await client.call_tool(
                    "documentation_start_adaptive_wizard",
                    {
                        "phase": "intake",
                        "source_plan_origin": "none",
                        "user_request": "안드로이드 날씨앱",
                        "project_root": str(tmp_path),
                        "request_key": "codex-plan-0001",
                        "suggested_answers": SUGGESTED,
                    },
                )
            )
            assert started["questions"] == first["intake_questions"]
            run_id = started["run_id"]
            submitted = _payload(
                await client.call_tool(
                    "documentation_submit_adaptive_wizard_answers",
                    {"run_id": run_id, "phase": "intake", "answers": INTAKE},
                )
            )
            assert (
                submitted["required_design_question_ids"]
                == second["intake"]["required_design_question_ids"]
            )
            assert (
                submitted["design_question_guidance"]
                == second["intake"]["design_question_guidance"]
            )
            _payload(
                await client.call_tool(
                    "documentation_start_adaptive_wizard",
                    {"phase": "design", "run_id": run_id, "design_questions": design_questions},
                )
            )
            done = _payload(
                await client.call_tool(
                    "documentation_submit_adaptive_wizard_answers",
                    {"run_id": run_id, "phase": "design", "answers": DESIGN_ANSWERS},
                )
            )
            assert done["status"] == "DRAFT_READY"

    # pytest-playwright가 같은 스레드에 이벤트 루프를 두므로 별도 스레드에서 실행한다.
    with ThreadPoolExecutor(max_workers=1) as executor:
        executor.submit(asyncio.run, scenario()).result()


def _run_count(db: Path) -> int:
    import sqlite3

    with sqlite3.connect(db) as connection:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if "adaptive_wizard_runs" not in tables:
            return 0
        return int(connection.execute("SELECT COUNT(*) FROM adaptive_wizard_runs").fetchone()[0])


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"intake_answers": {**INTAKE, "initial_audience": "없는값"}}, "답변 형식"),
        ({"intake_answers": INTAKE, "design_questions": []}, "2차 질문이 서버 계약"),
        ({"design_answers": {"x": "y"}}, "2차 질문과 함께"),
        ({"design_questions": []}, "intake_answers를 함께"),
        ({"intake_answers": {**INTAKE, "write_policy": "generate_only"}}, "알 수 없는 설문 항목"),
    ],
)
def test_preview_rejects_what_real_calls_reject(kwargs: dict[str, Any], message: str) -> None:
    preview = PreviewAdaptiveWizardUseCase(_Clock())
    with pytest.raises(PipelineError) as error:
        preview(SUGGESTED, **kwargs)
    assert message in f"{error.value.reason} {error.value.hint}"


def test_preview_rejects_design_answers_outside_options() -> None:
    preview = PreviewAdaptiveWizardUseCase(_Clock())
    guidance = preview(SUGGESTED, INTAKE).design_question_guidance
    questions = [
        AdaptiveWizardQuestion.model_validate(item)
        for item in _design_questions([q.model_dump(mode="json") for q in guidance])
    ]
    with pytest.raises(PipelineError, match="답변 형식"):
        preview(SUGGESTED, INTAKE, questions, {**DESIGN_ANSWERS, "design_offline": "maybe"})
