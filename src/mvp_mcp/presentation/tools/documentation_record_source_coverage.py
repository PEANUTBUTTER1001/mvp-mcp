"""기획안 원본 항목의 처리 결과를 기록하는 Tool."""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from mvp_mcp.domain.spec.candidate_lifecycle_usecase import RecordSourceCoverageUseCase
from mvp_mcp.domain.spec.source_plan_model import SourceCoverageEntry
from mvp_mcp.presentation._safe import safe_tool


def register_documentation_record_source_coverage_tool(
    mcp: FastMCP, use_case: RecordSourceCoverageUseCase
) -> None:
    @mcp.tool(
        annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False
        )
    )
    @safe_tool
    def documentation_record_source_coverage(
        run_id: str, expected_run_version: int, entries: list[SourceCoverageEntry]
    ) -> str:
        """기획안 항목을 어디에 옮겼는지, 또는 왜 옮기지 않았는지 기록한다(같은 ID는 교체).

        - `반영`: `locations`에 `docs/REQUIREMENTS.md#FR-001`처럼 문서와 그 안의 ID·절 제목을
          적는다. 원문의 수치·따옴표 문구·URL과 핵심어가 그 위치에 없으면 미처리로 남는다.
        - `변경`: 대화·설문에서 원문과 다르게 정한 항목. `locations`와 `reason`이 모두 필요하다.
        - `보류`·`제외`: `reason`만 적는다.

        처리 방법·위치·사유가 같은 항목은 `source_ids`로 묶는다. 응답의 `items`는 아직 고쳐야 할
        항목이며, 다음 호출에는 반환된 `run_version`을 사용한다.
        """

        return use_case(run_id, expected_run_version, entries).model_dump_json(indent=2)
