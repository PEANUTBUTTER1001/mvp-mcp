"""기획안 원본 항목이 빠진 문서가 검증·반영되지 않는지 확인하는 회귀 테스트."""

from __future__ import annotations

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from mcp.shared.memory import create_connected_server_and_client_session
from pydantic import ValidationError

from mvp_mcp.core.exceptions import PipelineError
from mvp_mcp.data.spec.source_plan_file_reader import SourcePlanFileReader
from mvp_mcp.data.spec.sqlite_adaptive_wizard_run_repository import (
    SqliteAdaptiveWizardRunRepository,
)
from mvp_mcp.domain.spec.adaptive_wizard_model import AdaptiveRunStatus, WritePolicy
from mvp_mcp.domain.spec.adaptive_wizard_usecase import StartAdaptiveWizardUseCase
from mvp_mcp.domain.spec.candidate_lifecycle_usecase import (
    GetSourceCoverageUseCase,
    RecordSourceCoverageUseCase,
    UpdateCandidateRequirementsUseCase,
)
from mvp_mcp.domain.spec.model import Priority, RequirementInput
from mvp_mcp.domain.spec.source_plan_model import (
    SourceCoverage,
    SourceCoverageEntry,
    SourceDisposition,
    SourcePlanOrigin,
)
from mvp_mcp.domain.spec.source_plan_policy import (
    build_source_plan,
    evaluate_source_coverage,
    references_source_plan,
    required_literals,
    split_source_items,
)
from mvp_mcp.main import build
from tests.test_candidate_package import _FixedClock, _wire, _write_valid_mvp_candidate

PLAN = """# 로또 앱

| 화면 | 동작 |
|---|---|
| **촬영** | `플래시` 켜기. 실패하면 `다시 촬영` 표시 |

- 번호는 1~45에서 6개
- 광고는 나중에 검토
- 배경색은 #3B37C4로 한다
"""

CONVERSATION = """# 기획안
## 확정
- 번호 6개를 뽑는다
## 보류
없음
## 제외
없음
## 미정
없음
## 대화 확인 목록
| 번호 | 사용자 발언 | 기획안 반영 위치 |
|---|---|---|
| 1 | 번호 뽑는 앱 만들자 | 확정 |
"""


def _entry(ids: list[str], disposition: str, locations=(), reason: str = "") -> SourceCoverageEntry:
    return SourceCoverageEntry(
        source_ids=ids,
        disposition=SourceDisposition(disposition),
        locations=list(locations),
        reason=reason,
    )


def _system(tmp_path: Path, policy: WritePolicy = WritePolicy.GENERATE_ONLY):
    run, runs, candidates, validate, preview, _apply, status, project, root = _wire(
        tmp_path, policy
    )
    run = runs.save(
        run.model_copy(
            update={
                "source_plan": build_source_plan(SourcePlanOrigin.FILE, "docs/PLAN.md", PLAN),
                "version": run.version + 1,
            }
        ),
        expected_version=run.version,
    )
    _write_valid_mvp_candidate(root)
    record = RecordSourceCoverageUseCase(runs, candidates, _FixedClock())
    coverage = GetSourceCoverageUseCase(runs, candidates)
    return run, runs, candidates, validate, preview, status, project, root, record, coverage


def _replace_requirement(root: Path, text: str) -> None:
    path = root / "docs/REQUIREMENTS.md"
    content = path.read_text(encoding="utf-8")
    path.write_text(content.replace("FR-001\nAC-001", f"{text}\nAC-001"), encoding="utf-8")


def test_split_keeps_every_table_row_list_sentence_and_code_block() -> None:
    items = split_source_items(PLAN + "\n```text\na\n\nb\n```\n\n## 빈 절\n")

    assert [item.text for item in items] == [
        "**촬영** | `플래시` 켜기",
        "**촬영** | 실패하면 `다시 촬영` 표시",
        "번호는 1~45에서 6개",
        "광고는 나중에 검토",
        "배경색은 #3B37C4로 한다",
        "a\n\nb",
        "빈 절",
    ]
    assert items[0].section == "로또 앱" and items[0].line == 5


def test_required_literals_find_numbers_phrases_colors_and_links() -> None:
    assert required_literals(
        "`저장` 후 1,000원, #3B37C4로, [문서](https://example.com/a), §3.2 참고"
    ) == ["https://example.com/a", "#3B37C4", "저장", "1,000"]


@pytest.mark.parametrize(
    ("request_text", "expected"),
    [
        ("docs/PLAN.md로 만들어줘", True),
        ("기획안 토대로 만들어줘", True),
        ("지금까지 대화한 내용으로 만들어줘", True),
        ("가" * 801, True),
        ("안드로이드 날씨앱 만들거야", False),
        ("설계 문서 작성 도구를 만들어줘", False),
        # 파일 형식이나 '대화 기반' 같은 말이 제품 설명이면 기획안 참조가 아니다.
        ("대화 기반 영어 학습 앱 만들어줘", False),
        ("대화 기반으로 영어를 배우는 앱", False),
        ("채팅 기반 상담 앱", False),
        ("대화 내용 기반 요약 앱", False),
        ("명세 기반 테스트 도구", False),
        ("워드 .docx 파일을 PDF로 바꾸는 앱", False),
        # 실제 원본을 가리키는 표현은 계속 막는다.
        ("기획안.docx로 만들어줘", True),
        ("PLAN.md 보고 만들어줘", True),
        ("기획안 기반 앱 만들어줘", True),
        ("대화한 내용 기반으로 만들어줘", True),
        ("대화 내용을 바탕으로 앱 만들어줘", True),
        ("대화 기반으로 만들어줘", True),
        ("요구사항 기준으로 만들어줘", True),
        ("PRD 기반으로 개발해줘", True),
    ],
)
def test_existing_plan_or_conversation_reference_is_detected(
    request_text: str, expected: bool
) -> None:
    assert references_source_plan(request_text) is expected


def test_start_requires_source_when_request_refers_to_one(tmp_path: Path) -> None:
    project = tmp_path / "project"
    (project / "docs").mkdir(parents=True)
    plan_path = project / "docs" / "PLAN.md"
    plan_path.write_text(PLAN, encoding="utf-8")
    runs = SqliteAdaptiveWizardRunRepository(tmp_path / "runs.sqlite3")
    start = StartAdaptiveWizardUseCase(runs, _FixedClock(), SourcePlanFileReader())
    request = ("docs/PLAN.md 기획안으로 만들어줘", str(project), "source-request-0001")

    with pytest.raises(PipelineError, match="원본 등록"):
        start(*request)
    run = start(*request, source_plan_origin=SourcePlanOrigin.FILE, source_plan_path="docs/PLAN.md")
    assert run.source_plan is not None and len(run.source_plan.items) == 5

    plan_path.write_text(PLAN + "\n- 추가 결정\n", encoding="utf-8")
    with pytest.raises(PipelineError, match="원본이 바뀌었습니다"):
        start(*request, source_plan_origin=SourcePlanOrigin.FILE, source_plan_path="docs/PLAN.md")


def test_reader_rejects_outside_and_unsupported_files(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    (tmp_path / "outside.md").write_text(PLAN, encoding="utf-8")
    (project / "plan.docx").write_bytes(b"x")
    reader = SourcePlanFileReader()

    for path, message in (
        ("../outside.md", "project_root 안"),
        (str(tmp_path / "outside.md"), "project_root 안"),
        ("plan.docx", ".md"),
        ("none.md", "찾을 수 없습니다"),
    ):
        with pytest.raises(ValueError, match=message):
            reader.read(str(project), path)


def test_conversation_plan_requires_statement_ledger() -> None:
    plan = build_source_plan(SourcePlanOrigin.CONVERSATION, "docs/P.md", CONVERSATION)
    assert "번호 6개를 뽑는다" in [item.text for item in plan.items]
    assert all("앱 만들자" not in item.text for item in plan.items)

    for broken, message in (
        (CONVERSATION.replace("## 미정\n없음\n", ""), "미정"),
        (CONVERSATION.replace("| 1 | 번호 뽑는 앱 만들자 | 확정 |\n", ""), "한 행씩"),
        (CONVERSATION.replace("만들자 | 확정 |", "만들자 | |"), "모든 행"),
    ):
        with pytest.raises(ValueError, match=message):
            build_source_plan(SourcePlanOrigin.CONVERSATION, "docs/P.md", broken)


def test_unrecorded_items_block_validation_and_preview(tmp_path: Path) -> None:
    run, _runs, _c, validate, preview, status, project, _root, *_ = _system(
        tmp_path, WritePolicy.SAFE_AUTO_APPLY
    )
    observed = status(run.id)
    assert not observed.candidate_valid
    revision = observed.current_candidate_revision

    result = validate(run.id, run.version, revision)

    assert not result.valid and "5개 중 5개" in result.issues[0]
    with pytest.raises(PipelineError):
        preview(run.id, run.version, revision)
    assert not (project / ".mvpmcp").exists()


def test_full_coverage_is_applied_with_original_text(tmp_path: Path) -> None:
    run, runs, _c, validate, preview, status, project, root, record, coverage = _system(
        tmp_path, WritePolicy.SAFE_AUTO_APPLY
    )
    _replace_requirement(root, "FR-001 촬영: `플래시` 켜기. 실패하면 `다시 촬영` 표시")
    entries = [
        _entry(["SRC-001", "SRC-002"], "반영", ["docs/REQUIREMENTS.md#FR-001"]),
        _entry(["SRC-003"], "반영", ["docs/REQUIREMENTS.md#FR-001"]),
        _entry(["SRC-004"], "보류", reason="원본에서 나중에 검토"),
        _entry(["SRC-005"], "제외", reason="시제품 단계에서 원문 참조"),
    ]
    result = record(run.id, run.version, entries)
    assert [item.id for item in result.items] == ["SRC-003"]
    assert "1, 45, 6" in (result.items[0].problem or "")

    path = root / "docs/REQUIREMENTS.md"
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "`다시 촬영` 표시", "`다시 촬영` 표시. 번호는 1~45에서 6개"
        ),
        encoding="utf-8",
    )
    assert coverage(run.id).unresolved_count == 0
    revision = status(run.id).current_candidate_revision
    validated = validate(run.id, result.run_version, revision)
    assert validated.valid, validated.issues
    assert any("`제외`" in item and "SRC-005" in item for item in validated.warnings)

    preview(run.id, validated.run_version, validated.candidate_revision)

    applied = runs.find_by_id(run.id)
    assert applied is not None and applied.status is AdaptiveRunStatus.APPLIED
    saved = next((project / ".mvpmcp").rglob("SOURCE_COVERAGE.md")).read_text(encoding="utf-8")
    assert "배경색은 #3B37C4로 한다" in saved and "docs/PLAN.md" in saved

    # 문서에서 문구가 다시 빠지면 이전 기록이 있어도 막힌다.
    path.write_text(path.read_text(encoding="utf-8").replace("`플래시`", "조명"), encoding="utf-8")
    assert [item.id for item in coverage(run.id).items] == ["SRC-001"]

    # 반영 뒤 기록을 바꾸면 이전 반영 이력을 남기고 다시 검증 단계로 돌아간다.
    record(
        run.id, applied.version, [_entry(["SRC-001"], "변경", entries[0].locations, "문구 변경")]
    )
    reopened = runs.find_by_id(run.id)
    assert reopened is not None and reopened.status is AdaptiveRunStatus.DRAFT_READY
    assert len(reopened.applied_candidate_cycles) == 1


def test_location_must_contain_the_item_not_just_exist_elsewhere() -> None:
    plan = build_source_plan(SourcePlanOrigin.FILE, "P.md", "- 알림은 하루 3번 보낸다\n")
    files = {
        "docs/REQUIREMENTS.md": (
            "## 요구사항\n- FR-001 로그인\n- FR-002 알림은 하루 3번 보낸다\n"
            "- FR-003 사진은 3장까지 올린다\n"
        )
    }

    def problem(location: str) -> str | None:
        coverage = {
            "SRC-001": SourceCoverage(disposition=SourceDisposition.REFLECTED, locations=[location])
        }
        return evaluate_source_coverage(plan, coverage, files)[0].problem

    assert problem("docs/REQUIREMENTS.md#FR-002") is None
    assert "3" in (problem("docs/REQUIREMENTS.md#FR-001") or "")
    assert "원문 내용" in (problem("docs/REQUIREMENTS.md#FR-003") or "")
    assert "찾을 수 없음" in (problem("docs/REQUIREMENTS.md#FR-00") or "")
    assert "문서가 없음" in (problem("docs/NONE.md#FR-002") or "")


def _reflected_problem(source: str, document: str) -> str | None:
    plan = build_source_plan(SourcePlanOrigin.FILE, "P.md", source)
    coverage = {
        "SRC-001": SourceCoverage(
            disposition=SourceDisposition.REFLECTED, locations=["docs/REQUIREMENTS.md#FR-001"]
        )
    }
    return evaluate_source_coverage(plan, coverage, {"docs/REQUIREMENTS.md": document})[0].problem


@pytest.mark.parametrize(
    "text",
    [
        "비밀번호는 SHA-256 해시로 보관",
        "파일은 UTF-8로 저장한다",
        "통신은 AES-128로 암호화",
        "FR-012 로그인은 5회까지",
    ],
)
def test_technical_names_with_numbers_can_be_reflected(text: str) -> None:
    assert _reflected_problem(f"- {text}", f"- FR-001 {text}") is None


def test_document_ids_are_not_evidence_but_technical_numbers_are_checked() -> None:
    changed = _reflected_problem(
        "- 비밀번호는 SHA-256 해시로 보관", "- FR-001 비밀번호는 SHA-1 해시로 보관"
    )
    assert "256" in (changed or "")
    for document_id in ("FR-012", "AC-012", "NFR-A11Y-012", "TASK-12", "RISK-012"):
        problem = _reflected_problem(
            "- 알림은 12번 보낸다", f"- FR-001 알림은 보낸다 ({document_id})"
        )
        assert "12" in (problem or ""), document_id


@pytest.mark.parametrize("fence", ["```", "~~~"])
def test_code_block_comment_does_not_end_the_section(fence: str) -> None:
    document = (
        f"## FR-001 설치\n{fence}bash\n# 주석\nrun\n{fence}\n설치 뒤 재시작 7초\n"
        "## FR-002 종료\n종료 대기 9초\n"
    )
    assert _reflected_problem("- 설치 뒤 재시작 7초", document) is None
    # 코드 블록 밖의 실제 다음 제목에서는 여전히 끝난다.
    assert "9" in (_reflected_problem("- 종료 대기 9초", document) or "")


def test_code_block_comment_does_not_end_a_list_item() -> None:
    document = "- FR-001 설치\n  ```bash\n  # 주석\n  run\n  ```\n  설치 뒤 재시작 7초\n"
    assert _reflected_problem("- 설치 뒤 재시작 7초", document) is None


def test_record_rejects_unknown_ids_and_missing_reasons(tmp_path: Path) -> None:
    run, *_rest, record, _coverage = _system(tmp_path)
    with pytest.raises(PipelineError, match="SRC-999"):
        record(run.id, run.version, [_entry(["SRC-999"], "보류", reason="x")])
    for args in (("제외",), ("반영",), ("변경", ["docs/REQUIREMENTS.md#FR-001"])):
        with pytest.raises(ValidationError):
            _entry(["SRC-001"], *args)


def test_registered_requirement_missing_from_document_blocks_validation(tmp_path: Path) -> None:
    run, runs, candidates, _v, _p, _a, status, _project, root = _wire(tmp_path)
    _write_valid_mvp_candidate(root)
    UpdateCandidateRequirementsUseCase(runs, candidates, _FixedClock())(
        run.id,
        run.version,
        [
            RequirementInput(
                title=title,
                description="설명",
                priority=Priority.P0,
                acceptance_criteria=["가", "나"],
            )
            for title in ("첫째", "둘째")
        ],
        "upsert",
    )

    issues = status(run.id).candidate_issues

    assert any("등록된 요구사항" in item and "FR-002" in item for item in issues)
    assert not any("FR-001," in item for item in issues)


def test_tool_requires_explicit_origin_and_registers_plan(tmp_path: Path, monkeypatch) -> None:
    project = tmp_path / "project"
    project.mkdir()
    (project / "PLAN.md").write_text(PLAN, encoding="utf-8")
    monkeypatch.setenv("MVP_OUTPUT_DIR", str(tmp_path / "out"))
    monkeypatch.setenv("MVP_ADAPTIVE_WIZARD_DB_PATH", str(tmp_path / "runs.sqlite3"))
    args = {
        "phase": "intake",
        "user_request": "로또 앱",
        "project_root": str(project),
        "request_key": "source-tool-0001",
    }

    async def scenario() -> None:
        async with create_connected_server_and_client_session(build()) as client:

            async def call(extra: dict) -> str:
                response = await client.call_tool(
                    "documentation_start_adaptive_wizard", {**args, **extra}
                )
                return response.content[0].text  # type: ignore[union-attr]

            assert "source_plan_origin" in await call({})
            started = json.loads(
                await call({"source_plan_origin": "file", "source_plan_path": "PLAN.md"})
            )
            assert started["source_plan"]["item_count"] == 5

    # pytest-playwright가 같은 스레드에 이벤트 루프를 두므로 별도 스레드에서 실행한다.
    with ThreadPoolExecutor(max_workers=1) as executor:
        executor.submit(asyncio.run, scenario()).result()
