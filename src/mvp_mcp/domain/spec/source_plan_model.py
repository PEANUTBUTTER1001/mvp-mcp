"""기획안 원본과 원본 항목별 처리 기록의 순수 계약.

서버는 사용자가 확정한 기획안을 항목으로 나눠 Run에 보관한다. 모델은 항목마다 후보 문서의 어디에
옮겼는지, 또는 왜 옮기지 않았는지를 기록하며, 기록이 없는 항목이 있으면 package는 유효하지 않다.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator


class SourcePlanOrigin(StrEnum):
    """문서를 만드는 기준. ``none``은 정한 내용이 거의 없는 한 줄 아이디어에만 쓴다."""

    FILE = "file"
    CONVERSATION = "conversation"
    NONE = "none"


class SourceDisposition(StrEnum):
    REFLECTED = "반영"
    CHANGED = "변경"
    DEFERRED = "보류"
    EXCLUDED = "제외"


class SourcePlanItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str = Field(pattern=r"^SRC-\d{3,}$")
    line: int = Field(ge=1)
    section: str = ""
    text: str = Field(min_length=1)


class SourcePlan(BaseModel):
    """Run 시작 시점의 기획안 snapshot. 이후 파일이 바뀌어도 이 항목으로 검사한다."""

    model_config = ConfigDict(frozen=True)

    origin: SourcePlanOrigin
    path: str = Field(min_length=1, max_length=1_000)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    items: list[SourcePlanItem] = Field(min_length=1)


class SourceCoverage(BaseModel):
    """원본 항목 하나의 처리 결과."""

    model_config = ConfigDict(frozen=True)

    disposition: SourceDisposition
    locations: list[str] = Field(default_factory=list, max_length=10)
    reason: str = Field(default="", max_length=1_000)

    @model_validator(mode="after")
    def _require_evidence(self) -> SourceCoverage:
        placed = self.disposition in {SourceDisposition.REFLECTED, SourceDisposition.CHANGED}
        if placed and not self.locations:
            raise ValueError(
                "반영·변경에는 locations(예: docs/REQUIREMENTS.md#FR-001)가 필요합니다."
            )
        if not placed and self.locations:
            raise ValueError("보류·제외에는 locations를 넣지 않고 reason만 적습니다.")
        if self.disposition is not SourceDisposition.REFLECTED and not self.reason.strip():
            raise ValueError("변경·보류·제외에는 reason이 필요합니다.")
        return self


class SourceCoverageEntry(SourceCoverage):
    """처리 방법·위치·사유가 같은 항목만 한 번에 묶어 보내는 입력."""

    source_ids: list[str] = Field(min_length=1, max_length=200)


class SourceCoverageItemStatus(BaseModel):
    """모델이 다음에 처리할 항목과 고칠 이유."""

    id: str
    line: int
    section: str
    text: str
    disposition: SourceDisposition | None = None
    locations: list[str] = Field(default_factory=list)
    reason: str = ""
    problem: str | None = None


class SourceCoverageResult(BaseModel):
    run_id: str
    run_version: int = Field(ge=0)
    source_path: str
    total_count: int = Field(ge=0)
    unresolved_count: int = Field(ge=0)
    disposition_counts: dict[str, int] = Field(default_factory=dict)
    items: list[SourceCoverageItemStatus] = Field(default_factory=list)
    next_offset: int | None = None
    next_action: str
