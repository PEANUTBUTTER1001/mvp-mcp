"""가이드 기반 문서 프로파일·렌더링·preview/apply 테스트."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

import pytest

from mvp_mcp.data.spec.guide_document_renderer import GuideDocumentRenderer
from mvp_mcp.data.spec.guide_package_renderer import GuidePackageRendererImpl
from mvp_mcp.data.spec.html_prototype_renderer import HtmlPrototypeRenderer
from mvp_mcp.data.spec.openapi_renderer import OpenApiRenderer
from mvp_mcp.data.spec.repository_document_exporter import RepositoryDocumentExporter
from mvp_mcp.domain.spec.documentation_model import (
    AuthCapability,
    AuthMethod,
    DataChange,
    DocumentationIntake,
    DocumentProfile,
    HttpApiMode,
    OtherRisk,
    PersonalDataType,
    Prototype4Attestation,
    PrototypePreview,
    RenderedDocumentationPackage,
    StorageNeed,
    StorageType,
    UiSurface,
)
from mvp_mcp.domain.spec.guide_contract import DOCUMENT_CONTRACTS
from mvp_mcp.domain.spec.model import (
    BusinessRule,
    DataEntity,
    DeliveryTestCase,
    DesignContract,
    ErrorState,
    ImplementationTask,
    InterfaceContract,
    OpenDecision,
    Priority,
    ProjectType,
    Requirement,
    RequirementKind,
    ScreenSpec,
    SpecDraft,
    UserFlow,
)
from mvp_mcp.domain.spec.stage_gate import validate_documentation


def _draft(root: Path, documentation: DocumentationIntake | None = None) -> SpecDraft:
    requirement = Requirement(
        id="FR-001",
        kind=RequirementKind.FR,
        title="이미지 라벨 저장",
        description="사용자는 이미지에 분류 라벨을 지정하고 저장한다.",
        priority=Priority.P0,
        acceptance_criteria=["유효한 라벨이 저장된다.", "빈 라벨은 저장되지 않는다."],
    )
    return SpecDraft(
        project_type=ProjectType.ML_PROJECT,
        user_request="이미지 라벨링부터 모델 학습까지 지원되는 프로그램",
        project_root=str(root),
        intake={
            "problem": "라벨링과 학습 도구가 분리되어 실험 재현이 어렵다.",
            "goal": "하나의 흐름에서 데이터셋을 만들고 학습 결과를 비교한다.",
            "target_users": "컴퓨터 비전 실험 담당자",
            "success_metrics": "샘플 데이터로 라벨링부터 학습 완료까지 한 세션에 수행",
        },
        features=["이미지 가져오기", "라벨 편집", "데이터셋 분할", "모델 학습"],
        tech_stack={"runtime": "Python", "ml": "PyTorch"},
        requirements=[requirement],
        design_contract=DesignContract(
            screens=[
                ScreenSpec(
                    name="라벨링 작업대",
                    route="/label",
                    purpose="이미지를 보고 라벨을 지정한다.",
                    ui_elements=["이미지 캔버스", "라벨 목록", "저장 버튼"],
                    states=["로딩", "빈 데이터셋", "편집 중", "저장 오류"],
                )
            ],
            user_flows=[
                UserFlow(
                    name="학습 데이터 준비",
                    steps=["이미지 선택", "라벨 지정", "검증", "데이터셋 저장"],
                    exception_paths=["지원하지 않는 파일은 격리"],
                )
            ],
            data_entities=[
                DataEntity(
                    name="Annotation",
                    fields=["image_id: UUID", "label: string"],
                    constraints=["label은 허용 목록 값"],
                )
            ],
            interfaces=[
                InterfaceContract(
                    name="Annotation API",
                    kind="HTTP API",
                    purpose="라벨을 저장한다.",
                    input_summary="image_id와 label",
                    output_summary="저장된 annotation",
                    error_cases=["지원하지 않는 label", "이미지 없음"],
                )
            ],
            business_rules=[
                BusinessRule(
                    title="라벨 허용 목록",
                    rule="프로젝트에 등록된 라벨만 저장한다.",
                    rationale="학습 클래스의 일관성을 유지한다.",
                )
            ],
            error_states=[
                ErrorState(
                    trigger="이미지 읽기 실패",
                    user_message="이미지를 열 수 없습니다.",
                    recovery="파일을 건너뛰고 오류 목록을 제공한다.",
                )
            ],
        ),
        tasks=[
            ImplementationTask(
                id="TASK-001",
                requirement_ids=["FR-001"],
                title="라벨 저장 구현",
                file_scope=["src/labeling.py"],
                done_when=["TEST-001 통과"],
            )
        ],
        test_cases=[
            DeliveryTestCase(
                id="TEST-001",
                requirement_ids=["FR-001"],
                scenario="유효한 라벨 저장",
                expected_result="annotation이 저장된다.",
                kind="automated",
            )
        ],
        scope_confirmed=True,
        status="confirmed",
        documentation=documentation
        or DocumentationIntake(
            ui_surfaces=[UiSurface.WEB],
            http_api_mode=HttpApiMode.NEW,
            storage_need=StorageNeed.REQUIRED,
            storage_types=[StorageType.FILE],
            auth_capabilities=[AuthCapability.LOGIN],
            auth_methods=[AuthMethod.PASSWORD],
            personal_data_types=[PersonalDataType.USER_CONTENT],
            other_risks=[OtherRisk.FILE_UPLOAD, OtherRisk.EXTERNAL_INPUT],
            prototype_preview=PrototypePreview.REQUIRED,
        ),
    )


def _renderer() -> GuidePackageRendererImpl:
    return GuidePackageRendererImpl(
        GuideDocumentRenderer(), OpenApiRenderer(), HtmlPrototypeRenderer()
    )


def test_profiles_are_selected_from_security_and_migration_signals() -> None:
    assert DocumentationIntake().profile is DocumentProfile.MVP_6
    assert (
        DocumentationIntake(auth_capabilities=[AuthCapability.UNDECIDED]).profile
        is DocumentProfile.MVP_6_SECURITY
    )
    assert (
        DocumentationIntake(existing_data_change=DataChange.CHANGES).profile
        is DocumentProfile.MVP_6_MIGRATION
    )
    assert (
        DocumentationIntake(
            existing_data_change=DataChange.CHANGES,
            other_risks=[OtherRisk.FILE_UPLOAD],
        ).profile
        is DocumentProfile.MVP_6_FULL_RISK
    )


def test_exclusive_and_dependent_survey_choices_are_rejected() -> None:
    with pytest.raises(ValueError, match="함께 선택"):
        DocumentationIntake(ui_surfaces=[UiSurface.NONE, UiSurface.WEB])
    with pytest.raises(ValueError, match="종류"):
        DocumentationIntake(storage_need=StorageNeed.REQUIRED)
    with pytest.raises(ValueError, match="로그인 방식"):
        DocumentationIntake(auth_capabilities=[AuthCapability.LOGIN])


def test_renderer_fills_every_guide_section_and_optional_artifacts(tmp_path: Path) -> None:
    package = _renderer().render(_draft(tmp_path))

    assert package.profile is DocumentProfile.MVP_6_SECURITY
    assert "docs/SECURITY_PRIVACY.md" in package.files
    assert "docs/MIGRATION_PLAN.md" not in package.files
    assert "api/openapi.yaml" in package.files
    assert "prototype/index.html" in package.files
    for filename, contract in DOCUMENT_CONTRACTS.items():
        if filename in {"MIGRATION_PLAN.md", "DELIVERY_CHECKLIST.md"}:
            continue
        path = filename if filename == "AGENTS.md" else f"docs/{filename}"
        content = package.files[path]
        for index, section in enumerate(contract.sections, start=1):
            assert f"## {index}. {section}" in content
        assert "## 이 문서가 결정하는 것" in content
        assert "owner: UNASSIGNED" in content
    html = package.files["prototype/index.html"]
    assert "NON-SSOT" in html
    assert "connect-src 'none'" in html
    assert "mvpmcp-prototype-metadata" in html
    assert "http://" not in html and "https://" not in html


def test_renderer_emits_architecture_stack_and_directory_ssot(tmp_path: Path) -> None:
    package = _renderer().render(_draft(tmp_path, DocumentationIntake()))

    architecture = package.files["docs/ARCHITECTURE.md"]
    implementation = package.files["docs/IMPLEMENTATION_PLAN.md"]
    header = "| 분류 | 기술·버전 | 역할 | 근거 상태 | 결정·근거 |\n|---|---|---|---|---|"
    assert header in architecture
    assert "| runtime | Python | 실행 환경 | CONFIRMED |" in architecture
    assert "```text\nsrc/  # [NEW]" in architecture
    assert "ARCHITECTURE.md" in implementation
    assert "디렉터리 구조" in implementation


def test_renderer_marks_wizard_default_stack_as_recommended(tmp_path: Path) -> None:
    draft = _draft(tmp_path, DocumentationIntake()).model_copy(
        update={"answers": {"tech_stack": "기본 스택 사용"}}
    )

    package = _renderer().render(draft)

    architecture = package.files["docs/ARCHITECTURE.md"]
    assert "| runtime | Python | 실행 환경 | RECOMMENDED |" in architecture
    assert "Wizard에서 유형 기본 스택 사용을 선택했다." in architecture


def test_prototype_four_requires_explicit_low_risk_attestations(tmp_path: Path) -> None:
    attestations = list(Prototype4Attestation)
    intake = DocumentationIntake(
        requested_profile=DocumentProfile.PROTOTYPE_4,
        prototype4_attestations=attestations,
    )
    assert intake.profile is DocumentProfile.PROTOTYPE_4
    package = _renderer().render(_draft(tmp_path, intake))
    assert {path for path in package.files if path.endswith(".md")} == {
        "README.md",
        "AGENTS.md",
        "docs/REQUIREMENTS.md",
        "docs/ARCHITECTURE.md",
        "docs/DELIVERY_CHECKLIST.md",
    }
    assert "docs/TEST_PLAN.md" not in package.files
    architecture = package.files["docs/ARCHITECTURE.md"]
    assert "| 분류 | 기술·버전 | 역할 | 근거 상태 | 결정·근거 |" in architecture
    assert "```text\nsrc/  # [NEW]" in architecture

    incomplete = intake.model_copy(update={"prototype4_attestations": attestations[:-1]})
    assert incomplete.profile is DocumentProfile.MVP_6
    risky = intake.model_copy(update={"other_risks": [OtherRisk.FILE_UPLOAD]})
    assert risky.profile is DocumentProfile.MVP_6_SECURITY


def test_pending_decision_blocks_preview(tmp_path: Path) -> None:
    draft = _draft(
        tmp_path,
        DocumentationIntake(auth_capabilities=[AuthCapability.UNDECIDED]),
    )
    result = validate_documentation(draft)
    assert result.bundle_valid
    assert not result.implementation_ready
    assert any("계획 미정" in item for item in result.blocking_items)


def test_resolved_design_decision_does_not_block_preview(tmp_path: Path) -> None:
    draft = _draft(tmp_path)
    assert draft.design_contract is not None
    draft.design_contract.open_decisions = [
        OpenDecision(
            topic="GUI 프레임워크",
            reason="Windows Python GUI 기본안",
            impact="화면과 패키징",
            status="resolved",
            decision="PySide6",
            source="recommended_default",
            confidence="high",
        )
    ]
    result = validate_documentation(draft)

    assert result.bundle_valid
    assert result.implementation_ready


def test_preview_apply_and_stale_prototype_flow(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    output = tmp_path / "server-output"
    draft = _draft(project)
    exporter = RepositoryDocumentExporter(str(output))

    preview = exporter.preview(
        "renderer-preview-0001", draft.project_root, _renderer().render(draft)
    )
    assert not (project / ".mvpmcp").exists()
    assert not preview.conflicts
    assert any(item.relative_path == "prototype/index.html" for item in preview.artifacts)
    applied = exporter.apply(
        preview.preview_id,
        preview.manifest_sha256,
        "project-owner",
        "생성 파일과 경로를 확인함",
    )
    assert applied.status == "APPLIED"
    package_root = project / ".mvpmcp" / "renderer-preview-0001"
    assert (package_root / "prototype" / "index.html").is_file()
    assert (package_root / ".manifest.json").is_file()

    updated = draft.model_copy(
        update={
            "documentation": draft.documentation.model_copy(
                update={"prototype_preview": PrototypePreview.NOT_REQUIRED}
            )
        }
    )
    next_preview = exporter.preview(
        "renderer-preview-0001", updated.project_root, _renderer().render(updated)
    )
    assert "prototype/index.html" in next_preview.stale_outputs
    assert (package_root / "prototype" / "index.html").is_file()


def test_unmanaged_conflict_blocks_all_target_writes(tmp_path: Path) -> None:
    project = tmp_path / "project"
    conflict = project / ".mvpmcp" / "renderer-conflict-0001" / "docs" / "REQUIREMENTS.md"
    conflict.parent.mkdir(parents=True)
    conflict.write_text("user-owned", encoding="utf-8")
    draft = _draft(project)
    exporter = RepositoryDocumentExporter(str(tmp_path / "preview"))
    preview = exporter.preview(
        "renderer-conflict-0001", draft.project_root, _renderer().render(draft)
    )

    assert "docs/REQUIREMENTS.md" in preview.conflicts
    result = exporter.apply(preview.preview_id, preview.manifest_sha256, "owner", "검토함")
    assert result.status == "BLOCKED"
    assert conflict.read_text(encoding="utf-8") == "user-owned"
    assert not (project / ".mvpmcp" / "renderer-conflict-0001" / "AGENTS.md").exists()


def test_apply_rejects_manifest_changed_after_preview(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    draft = _draft(project)
    exporter = RepositoryDocumentExporter(str(tmp_path / "preview"))
    initial = exporter.preview(
        "renderer-manifest-0001", draft.project_root, _renderer().render(draft)
    )
    exporter.apply(initial.preview_id, initial.manifest_sha256, "owner", "초기 승인")

    preview = exporter.preview(
        "renderer-manifest-0001", draft.project_root, _renderer().render(draft)
    )
    manifest = project / ".mvpmcp" / "renderer-manifest-0001" / ".manifest.json"
    manifest.write_text('{"tampered": true}\n', encoding="utf-8")

    with pytest.raises(ValueError, match="preview 이후 대상 파일이 변경"):
        exporter.apply(preview.preview_id, preview.manifest_sha256, "owner", "재승인")


_ROLLBACK_FILES = ("docs/A.md", "docs/B.md", "docs/C.md", "docs/D.md")


def _text_package(body: str) -> RenderedDocumentationPackage:
    return RenderedDocumentationPackage(
        profile=DocumentProfile.MVP_6,
        source_contract_sha256="a" * 64,
        files={name: f"{name} {body}\n" for name in _ROLLBACK_FILES},
    )


@pytest.mark.parametrize("unrestorable", [None, "B.md"])
def test_failed_apply_restores_the_rest_and_keeps_unrestored_backup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    unrestorable: str | None,
) -> None:
    """D 적용이 실패한 뒤 B 복구까지 실패해도 A·C는 되돌리고 B의 이전 본문을 남긴다."""

    project = tmp_path / "project"
    project.mkdir()
    exporter = RepositoryDocumentExporter(str(tmp_path / "preview"))
    first = exporter.preview("rollback-0001", str(project), _text_package("v1"))
    exporter.apply(first.preview_id, first.manifest_sha256, "owner", "v1 승인")
    target = project / ".mvpmcp" / "rollback-0001"
    before = {path: path.read_bytes() for path in target.rglob("*") if path.is_file()}
    second = exporter.preview("rollback-0001", str(project), _text_package("v2"))
    replace = os.replace

    def failing(source: Any, destination: Any) -> None:
        name = Path(destination).name
        if "staged" in Path(source).parts and name == "D.md":
            raise PermissionError(13, "apply failed", str(destination))
        if "backup" in Path(source).parts and name == unrestorable:
            raise PermissionError(13, "restore failed", str(destination))
        replace(source, destination)

    with monkeypatch.context() as patch, caplog.at_level(logging.ERROR):
        patch.setattr(os, "replace", failing)
        with pytest.raises(PermissionError, match="apply failed"):
            exporter.apply(second.preview_id, second.manifest_sha256, "owner", "v2 승인")

    transactions = target / ".transactions"
    after = {
        path: path.read_bytes()
        for path in target.rglob("*")
        if path.is_file() and transactions not in path.parents
    }
    if unrestorable is None:
        assert after == before
        assert not transactions.exists()
        assert not caplog.records
    else:
        lost = target / "docs" / unrestorable
        assert after == {**before, lost: b"docs/B.md v2\n"}
        (transaction,) = transactions.iterdir()
        assert (transaction / "backup" / "docs" / unrestorable).read_bytes() == before[lost]
        assert not (transaction / "staged").exists()
        assert "docs/B.md" in caplog.text and str(transaction / "backup") in caplog.text

    # 같은 후보를 다시 미리보기해 반영하면 새 버전으로 수렴한다.
    retry = exporter.preview("rollback-0001", str(project), _text_package("v2"))
    applied = exporter.apply(retry.preview_id, retry.manifest_sha256, "owner", "재승인")
    assert applied.status == "APPLIED"
    assert all((target / name).read_text("utf-8") == f"{name} v2\n" for name in _ROLLBACK_FILES)


def test_repeated_preview_replaces_only_the_same_package(tmp_path: Path) -> None:
    exporter = RepositoryDocumentExporter(str(tmp_path / "preview"))
    first_project, second_project = tmp_path / "first", tmp_path / "second"
    first_project.mkdir()
    second_project.mkdir()
    other_spec = exporter.preview("repeat-0002", str(first_project), _text_package("v1"))
    other_project = exporter.preview("repeat-0001", str(second_project), _text_package("v1"))
    previews = [
        exporter.preview("repeat-0001", str(first_project), _text_package(f"v{index}"))
        for index in range(3)
    ]

    latest = previews[-1]
    assert set(exporter._previews) == {
        other_spec.preview_id,
        other_project.preview_id,
        latest.preview_id,
    }
    # 디스크의 미리보기 사본은 그대로 보존한다.
    assert all(Path(item.preview_directory).is_dir() for item in previews)
    with pytest.raises(ValueError, match="다시 preview"):
        exporter.apply(previews[0].preview_id, previews[0].manifest_sha256, "owner", "이전 승인")
    applied = exporter.apply(latest.preview_id, latest.manifest_sha256, "owner", "최신 승인")
    assert applied.status == "APPLIED"
