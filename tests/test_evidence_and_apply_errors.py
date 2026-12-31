"""구현 증거 보관, 반영 오류 안내, 줄바꿈 충돌 판단, 이력 한도 회귀 테스트."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from mcp.server.fastmcp import FastMCP
from pydantic import ValidationError

from mvp_mcp.core.exceptions import PipelineError
from mvp_mcp.data.spec.sqlite_adaptive_wizard_run_repository import (
    SqliteAdaptiveWizardRunRepository,
)
from mvp_mcp.domain.spec.adaptive_wizard_model import (
    AdaptiveRunStatus,
    AdaptiveWizardRun,
    WritePolicy,
)
from mvp_mcp.domain.spec.candidate_lifecycle_model import (
    AppliedCandidateCycle,
    SupersededEvidence,
)
from mvp_mcp.domain.spec.model import VerificationStatus
from mvp_mcp.main import build
from mvp_mcp.presentation._safe import safe_tool
from tests import test_candidate_package as package_case
from tests import test_implementation as implementation_case

_TESTS = ("TEST-003", "TEST-005", "TEST-007")


def _call(server: FastMCP, name: str, **arguments: Any) -> str:
    response: Any = asyncio.run(server.call_tool(name, arguments))
    content = response[0] if isinstance(response, tuple) else response
    return str(content[0].text)


def _server(monkeypatch: pytest.MonkeyPatch, output: Path, database: Path) -> FastMCP:
    monkeypatch.setenv("MVP_OUTPUT_DIR", str(output))
    monkeypatch.setenv("MVP_ADAPTIVE_WIZARD_DB_PATH", str(database))
    return build()


def _package_server(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FastMCP:
    return _server(monkeypatch, tmp_path / "server-output", tmp_path / "adaptive-runs.sqlite3")


def _package(tmp_path: Path, policy: WritePolicy) -> tuple[str, Path, Path]:
    """run_id, 반영 대상 폴더, 후보 폴더. 후보는 저장 Tool처럼 LF로 맞춘다."""

    run, *_, project, candidate = package_case._wire(tmp_path, policy)
    package_case._write_valid_mvp_candidate(candidate)
    for path in candidate.rglob("*.md"):
        path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n"))
    return run.id, project / ".mvpmcp" / str(run.spec_id), candidate


def _preview(server: FastMCP, run_id: str) -> str:
    status = json.loads(_call(server, "documentation_package_status", run_id=run_id))
    validated = json.loads(
        _call(
            server,
            "documentation_validate_package",
            run_id=run_id,
            run_version=status["run_version"],
            candidate_revision=status["current_candidate_revision"],
        )
    )
    return _call(
        server,
        "documentation_preview_package",
        run_id=run_id,
        run_version=validated["run_version"],
        candidate_revision=validated["candidate_revision"],
    )


def _apply(server: FastMCP, run_id: str, prepared: dict[str, Any]) -> str:
    return _call(
        server,
        "documentation_apply_package",
        run_id=run_id,
        run_version=prepared["run_version"],
        preview_id=prepared["preview"]["preview_id"],
        manifest_sha256=prepared["preview"]["manifest_sha256"],
        approved_by="owner",
        approval_note="확인",
    )


@pytest.mark.parametrize("stage", ["requirements", "architecture", "delivery"])
def test_contract_change_keeps_previous_evidence_as_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stage: str
) -> None:
    run, runs, *_, record, _link, _project = implementation_case._wire(tmp_path)
    for test_id in _TESTS:
        record(
            run.id,
            implementation_case._evidence(test_id, VerificationStatus.PASS),
            f"key-{test_id}",
        )
    server = _server(monkeypatch, tmp_path / "out", tmp_path / "runs.sqlite3")
    released = json.loads(
        _call(
            server,
            "documentation_record_candidate_release",
            run_id=run.id,
            expected_run_version=run.version + len(_TESTS),
            record={
                "id": "REL-20261116-01",
                "status": "RELEASED",
                "commit": "abc1234",
                "artifact": "dist/app.zip",
                "checksum_sha256": "c" * 64,
                "executor": "owner",
                "executed_at": implementation_case.NOW.isoformat(),
                "evidence": "release checklist",
            },
            idempotency_key="release-history-0001",
        )
    )
    lifecycle = run.candidate_lifecycle
    payloads: dict[str, dict[str, Any]] = {
        "requirements": {
            "requirements": [
                {
                    "title": "취소",
                    "description": "예약을 취소한다",
                    "priority": "P1",
                    "acceptance_criteria": ["취소된다"],
                }
            ]
        },
        "architecture": {"contract": {}},
        "delivery": {
            "tasks": [item.model_dump() for item in lifecycle.tasks],
            "tests": [item.model_dump() for item in lifecycle.test_cases],
        },
    }
    result = json.loads(
        _call(
            server,
            f"documentation_update_candidate_{stage}",
            run_id=run.id,
            expected_run_version=released["run_version"],
            **payloads[stage],
        )
    )

    assert result["superseded_test_count"] == 3
    assert result["superseded_release_count"] == 1
    assert "superseded_evidence" in result["next_action"]
    status = json.loads(_call(server, "documentation_package_status", run_id=run.id))
    # 이전 PASS는 현재 결과가 아니라 이력으로만 남는다.
    assert status["candidate_lifecycle"]["verification"] == []
    assert status["candidate_lifecycle"]["releases"] == []
    (kept,) = status["superseded_evidence"]
    assert [item["test_id"] for item in kept["verification"]] == list(_TESTS)
    assert all(item["evidence_path"] for item in kept["verification"])
    assert [item["id"] for item in kept["test_cases"]] == list(_TESTS)
    (release,) = kept["releases"]
    assert (release["id"], release["evidence"]) == ("REL-20261116-01", "release checklist")

    # 보관할 새 기록이 없으면 빈 이력을 쌓지 않는다.
    again = json.loads(
        _call(
            server,
            "documentation_update_candidate_requirements",
            run_id=run.id,
            expected_run_version=result["run_version"],
            **payloads["requirements"],
        )
    )
    assert again["superseded_test_count"] == again["superseded_release_count"] == 0
    saved = runs.find_by_id(run.id)
    assert saved is not None and len(saved.superseded_evidence) == 1


def test_start_rejects_missing_project_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    server = _package_server(monkeypatch, tmp_path)
    arguments = {
        "phase": "intake",
        "user_request": "날씨 앱",
        "project_root": str(tmp_path / "new-app"),
        "request_key": "missing-root-0001",
        "source_plan_origin": "none",
    }

    rejected = _call(server, "documentation_start_adaptive_wizard", **arguments)
    assert "프로젝트 폴더가 없습니다" in rejected and "내부 오류" not in rejected
    (tmp_path / "new-app").mkdir()
    started = _call(server, "documentation_start_adaptive_wizard", **arguments)
    assert json.loads(started)["status"] == "INTAKE_OPEN"


def test_status_explains_removed_project_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_id, target, _candidate = _package(tmp_path, WritePolicy.SAFE_AUTO_APPLY)
    target.parent.parent.rmdir()

    message = _call(
        _package_server(monkeypatch, tmp_path), "documentation_package_status", run_id=run_id
    )
    assert "프로젝트 루트가 존재하는 디렉터리가 아닙니다" in message
    assert "내부 오류" not in message


def test_manual_apply_after_restart_asks_for_new_preview(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_id, target, _candidate = _package(tmp_path, WritePolicy.MANUAL_APPLY)
    prepared = json.loads(_preview(_package_server(monkeypatch, tmp_path), run_id))
    restarted = _package_server(monkeypatch, tmp_path)

    message = _apply(restarted, run_id, prepared)
    assert "다시 preview" in message and "documentation_preview_package" in message
    assert "내부 오류" not in message and not target.exists()
    # 안내대로 다시 미리보기하면 반영된다.
    retried = json.loads(_apply(restarted, run_id, json.loads(_preview(restarted, run_id))))
    assert retried["status"] == "APPLIED"


def test_locked_document_is_explained_and_restored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_id, target, candidate = _package(tmp_path, WritePolicy.SAFE_AUTO_APPLY)
    server = _package_server(monkeypatch, tmp_path)
    assert json.loads(_preview(server, run_id))["status"] == "APPLIED"
    before = {path: path.read_bytes() for path in target.rglob("*") if path.is_file()}
    for path in candidate.rglob("*.md"):
        path.write_bytes(path.read_bytes() + b"\nmore\n")
    replace = os.replace

    def locked(source: Any, destination: Any) -> None:
        if Path(destination) == target / "docs" / "TEST_PLAN.md" and "staged" in str(source):
            raise PermissionError(13, "Permission denied", str(source), None, str(destination))
        replace(source, destination)

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", locked)
        message = _preview(server, run_id)
    assert "TEST_PLAN.md" in message and "닫" in message
    assert "내부 오류" not in message
    assert before == {path: path.read_bytes() for path in target.rglob("*") if path.is_file()}
    assert json.loads(_preview(server, run_id))["status"] == "APPLIED"


def test_unexpected_export_error_stays_hidden(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_id, _target, _candidate = _package(tmp_path, WritePolicy.SAFE_AUTO_APPLY)
    server = _package_server(monkeypatch, tmp_path)

    def broken(_source: Any, _destination: Any) -> None:
        raise RuntimeError("secret-detail")

    monkeypatch.setattr(os, "replace", broken)
    message = _preview(server, run_id)
    assert "내부 오류" in message and "secret-detail" not in message


@pytest.mark.parametrize("stored", [b"\n", b"\r\n"])
def test_line_ending_change_is_not_a_user_edit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stored: bytes
) -> None:
    """Git이 체크아웃·커밋하며 바꾼 줄바꿈은 충돌이 아니고, 본문 수정은 계속 충돌이다."""

    run_id, target, candidate = _package(tmp_path, WritePolicy.SAFE_AUTO_APPLY)
    for path in candidate.rglob("*.md"):
        path.write_bytes(path.read_bytes().replace(b"\n", stored))
    converted = b"\r\n" if stored == b"\n" else b"\n"
    server = _package_server(monkeypatch, tmp_path)
    assert json.loads(_preview(server, run_id))["status"] == "APPLIED"
    for path in target.rglob("*.md"):
        path.write_bytes(path.read_bytes().replace(stored, converted))

    (candidate / "README.md").write_bytes(b"# Candidate package" + stored + b"updated" + stored)
    updated = json.loads(_preview(server, run_id))
    assert updated["status"] == "APPLIED"
    assert updated["auto_apply"]["applied_outputs"] == ["README.md", ".manifest.json"]
    assert b"updated" in (target / "README.md").read_bytes()

    edited = target / "docs" / "TEST_PLAN.md"
    edited.write_bytes(edited.read_bytes() + b"x")
    (candidate / "README.md").write_bytes(b"# Candidate package" + stored + b"again" + stored)
    blocked = json.loads(_preview(server, run_id))
    assert blocked["status"] == "CONFLICTED"
    assert blocked["preview"]["conflicts"] == ["docs/TEST_PLAN.md"]
    assert edited.read_bytes().endswith(b"x")


def test_run_stays_readable_after_many_apply_cycles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run, runs, *_ = implementation_case._wire(tmp_path)
    cycle = AppliedCandidateCycle(
        lifecycle_revision=1,
        candidate_revision="a" * 64,
        preview_id="preview-old",
        manifest_sha256="b" * 64,
        applied_at=implementation_case.NOW,
    )
    run = runs.save(
        run.model_copy(
            update={"applied_candidate_cycles": [cycle] * 64, "version": run.version + 1}
        ),
        expected_version=run.version,
    )
    server = _server(monkeypatch, tmp_path / "out", tmp_path / "runs.sqlite3")
    _call(
        server,
        "documentation_update_candidate_architecture",
        run_id=run.id,
        expected_run_version=run.version,
        contract={},
    )

    status = json.loads(_call(server, "documentation_package_status", run_id=run.id))
    assert len(status["applied_candidate_cycles"]) == 65


def test_repository_refuses_to_store_unreadable_run(tmp_path: Path) -> None:
    """읽을 때만 드러나는 잘못된 상태는 저장하지 않고 이전 기록을 지킨다."""

    run, runs, *_ = implementation_case._wire(tmp_path)
    assert isinstance(runs, SqliteAdaptiveWizardRunRepository)
    broken = run.model_copy(update={"preview_conflicts": ["x"] * 65, "version": run.version + 1})

    with pytest.raises(ValueError):
        runs.save(broken, expected_version=run.version)
    assert runs.find_by_id(run.id) == run


def test_repository_closes_every_connection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """열린 연결이 남으면 Windows에서 DB 파일을 옮기거나 지울 수 없다."""

    opened: list[sqlite3.Connection] = []
    connect = sqlite3.connect

    def tracked(*args: Any, **kwargs: Any) -> sqlite3.Connection:
        opened.append(connect(*args, **kwargs))
        return opened[-1]

    monkeypatch.setattr(sqlite3, "connect", tracked)
    run, runs, *_ = implementation_case._wire(tmp_path)
    changed = run.model_copy(update={"version": run.version + 1})
    assert runs.create_or_get(run) == (run, False)
    assert runs.save(changed, expected_version=run.version) == changed
    with pytest.raises(PipelineError):
        runs.save(changed, expected_version=run.version)
    assert runs.find_by_id(run.id) == changed

    assert len(opened) >= 5
    for connection in opened:
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            connection.execute("SELECT 1")
    (tmp_path / "runs.sqlite3").unlink()


@pytest.mark.parametrize("operation", ["save", "read"])
def test_unreadable_run_is_reported_as_internal_error(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, operation: str
) -> None:
    """저장된 상태의 문제를 사용자 입력 오류로 안내하지 않고 로그를 남긴다."""

    run, runs, *_ = implementation_case._wire(tmp_path)
    broken = run.model_copy(update={"preview_conflicts": ["x"] * 65, "version": run.version + 1})
    if operation == "read":
        connection = sqlite3.connect(tmp_path / "runs.sqlite3")
        connection.execute(
            "UPDATE adaptive_wizard_runs SET payload_json = ?", (broken.model_dump_json(),)
        )
        connection.commit()
        connection.close()

    @safe_tool
    def use_run() -> str:
        if operation == "save":
            runs.save(broken, expected_version=run.version)
        else:
            runs.find_by_id(run.id)
        return "성공"

    with caplog.at_level(logging.ERROR):
        message = use_run()
    assert "내부 오류" in message and "64" not in message
    assert any(record.exc_info for record in caplog.records)


def test_run_before_candidate_cannot_hold_superseded_evidence(tmp_path: Path) -> None:
    run, *_ = implementation_case._wire(tmp_path)
    fields: dict[str, Any] = {
        "id": run.id,
        "request_key": run.request_key,
        "user_request": run.user_request,
        "project_root": run.project_root,
        "status": AdaptiveRunStatus.INTAKE_OPEN,
        "intake_questions": run.intake_questions,
        "created_at": run.created_at,
        "updated_at": run.updated_at,
    }
    assert AdaptiveWizardRun(**fields).superseded_evidence == []
    kept = SupersededEvidence(lifecycle_revision=1, superseded_at=implementation_case.NOW)
    with pytest.raises(ValidationError, match="DRAFT_READY 이후"):
        AdaptiveWizardRun(**fields, superseded_evidence=[kept])
