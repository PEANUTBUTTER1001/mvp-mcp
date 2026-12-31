"""기획안 원본 항목과 처리 상태를 조회하는 읽기 전용 Tool."""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from mvp_mcp.domain.spec.candidate_lifecycle_usecase import GetSourceCoverageUseCase
from mvp_mcp.presentation._safe import safe_tool


def register_documentation_source_coverage_tool(
    mcp: FastMCP, use_case: GetSourceCoverageUseCase
) -> None:
    @mcp.tool(
        annotations=ToolAnnotations(
            readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
        )
    )
    @safe_tool
    def documentation_source_coverage(
        run_id: str, offset: int = 0, limit: int = 100, unresolved_only: bool = True
    ) -> str:
        """기획안 항목(SRC-001…)의 원문, 처리 상태, 고칠 문제를 나눠 반환한다.

        `next_offset`이 null이 될 때까지 이어서 읽는다. 기본은 처리되지 않은 항목만 반환하며,
        처리 여부는 호출할 때마다 현재 candidate 문서와 다시 대조해 계산한다.
        """

        return use_case(run_id, offset, limit, unresolved_only).model_dump_json(indent=2)
