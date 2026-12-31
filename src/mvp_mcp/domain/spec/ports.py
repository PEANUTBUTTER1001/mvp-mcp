"""도메인이 의존하는 외부 협력자(Port) 인터페이스.

Domain 은 시계/저장소를 직접 알지 못한다. UseCase 는 여기 정의된 ``Protocol`` 에만
의존하고, 실제 구현체는 ``data`` 레이어에 두며 ``main.py``(Composition Root)에서
주입한다.
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from datetime import datetime
from typing import Protocol

from .candidate_file_model import CandidateFileMetadata
from .candidate_package_model import CandidatePackageSource, ManagedPackageStatus
from .documentation_model import (
    DocumentationApplyResult,
    DocumentationPreview,
    RenderedDocumentationPackage,
)
from .model import SpecDraft


class Clock(Protocol):
    """현재 시각을 제공하는 시계(비결정성 격리·테스트 고정용 Port)."""

    def now(self) -> datetime:
        """현재 시각을 반환한다."""
        ...


class CandidatePackageWorkspace(Protocol):
    """서버가 발급한 Run 전용 candidate workspace I/O Port.

    같은 ``run_id``에는 재시작 뒤에도 동일한 canonical root 문자열을 반환한다. Domain은
    이 값을 파일 경로로 해석하지 않고, Port가 발급한 opaque workspace 식별자로만 비교한다.
    """

    def ensure_workspace(self, run_id: str) -> str: ...

    def read(self, run_id: str, candidate_root: str) -> CandidatePackageSource: ...

    def write_generated(self, run_id: str, candidate_root: str, files: dict[str, str]) -> None: ...

    def exclusive(self, run_id: str) -> AbstractContextManager[None]: ...

    def write_file(
        self,
        run_id: str,
        candidate_root: str,
        relative_path: str,
        content: str,
        expected_sha256: str | None,
    ) -> CandidateFileMetadata: ...


class DesignArtifactRenderer(Protocol):
    def render(self, draft: SpecDraft) -> dict[str, str]: ...


class GuidePackageRenderer(Protocol):
    """검증된 구조화 계약을 표준 문서 패키지로 렌더링한다."""

    def render(self, draft: SpecDraft) -> RenderedDocumentationPackage: ...


class RepositoryDocumentationExporter(Protocol):
    """렌더링 패키지의 preview와 승인된 apply를 수행한다."""

    def preview(
        self, spec_id: str, project_root: str, package: RenderedDocumentationPackage
    ) -> DocumentationPreview: ...

    def apply(
        self,
        preview_id: str,
        manifest_sha256: str,
        approved_by: str,
        approval_note: str,
    ) -> DocumentationApplyResult: ...

    def status(self, spec_id: str, project_root: str) -> ManagedPackageStatus: ...


class SourcePlanReader(Protocol):
    """대상 프로젝트 폴더 확인과 사용자가 확정한 기획안 원본 읽기 Port."""

    def project_exists(self, project_root: str) -> bool:
        """프로젝트 루트가 실제 폴더인지 확인한다."""
        ...

    def read(self, project_root: str, path: str) -> tuple[str, str]:
        """프로젝트 기준 상대 경로와 전문을 반환한다. 읽을 수 없으면 ``ValueError``."""
        ...


class ProjectRootTextFile(Protocol):
    """대상 프로젝트 루트의 사람 소유 텍스트 파일(예: AGENTS.md) 읽기·조건부 교체 Port.

    구현체는 프로젝트 루트 밖 경로·symlink를 거부하고, 교체 직전 현재 해시가 기대값과 같을 때만
    원자적으로 쓴다. 파일이 없으면 ``read``는 ``None``을 반환한다.
    """

    def read(self, project_root: str, relative_path: str) -> str | None: ...

    def replace_if_unchanged(
        self,
        project_root: str,
        relative_path: str,
        content: str,
        expected_sha256: str | None,
    ) -> bool:
        """현재 내용 해시가 기대값과 같을 때만 쓰고 True. 다르면 쓰지 않고 False."""
        ...
