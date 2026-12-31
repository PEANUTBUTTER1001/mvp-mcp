"""대상 프로젝트 안의 기획안 텍스트 파일을 읽는 구현체."""

from __future__ import annotations

from pathlib import Path

_MAX_BYTES = 1_000_000
_SUFFIXES = {".md", ".markdown", ".txt"}


class SourcePlanFileReader:
    """프로젝트 루트 안의 UTF-8 텍스트만 읽는다. 루트 밖 경로와 symlink는 거부한다."""

    def project_exists(self, project_root: str) -> bool:
        return Path(project_root).is_dir()

    def read(self, project_root: str, path: str) -> tuple[str, str]:
        root = Path(project_root).resolve()
        candidate = Path(path) if Path(path).is_absolute() else root / path
        resolved = candidate.resolve()
        if candidate.is_symlink() or root not in resolved.parents:
            raise ValueError(
                "기획안은 project_root 안에 있어야 합니다. 밖에 있으면 내용을 바꾸지 말고 "
                "docs/ 아래로 복사해 그 경로를 사용하세요."
            )
        if resolved.suffix.lower() not in _SUFFIXES:
            raise ValueError(
                "기획안은 .md, .markdown, .txt만 읽을 수 있습니다. 다른 형식은 전문을 .md로 "
                "옮겨 저장하세요."
            )
        if not resolved.is_file():
            raise ValueError(f"기획안 파일을 찾을 수 없습니다: {path}")
        if resolved.stat().st_size > _MAX_BYTES:
            raise ValueError("기획안 파일이 1MB를 넘습니다. 제품·기능 단위로 나누세요.")
        try:
            content = resolved.read_bytes().decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError("기획안은 UTF-8로 저장되어야 합니다.") from exc
        return resolved.relative_to(root).as_posix(), content
