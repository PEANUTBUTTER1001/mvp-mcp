"""기획안을 항목으로 나누고 후보 문서와 결정적으로 대조하는 규칙."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Mapping
from functools import cache
from typing import NamedTuple

from .source_plan_model import (
    SourceCoverage,
    SourceCoverageItemStatus,
    SourceDisposition,
    SourcePlan,
    SourcePlanItem,
    SourcePlanOrigin,
)

SOURCE_COVERAGE_PATH = "docs/SOURCE_COVERAGE.md"
CONVERSATION_LEDGER_SECTION = "대화 확인 목록"
CONVERSATION_SECTIONS = ("확정", "보류", "제외", "미정", CONVERSATION_LEDGER_SECTION)
MAX_SOURCE_ITEMS = 3_000
# 이보다 긴 요청문은 그 자체가 기획안이므로 원본 파일로 남겨야 한다.
MAX_IDEA_ONLY_REQUEST = 800

_HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
_FENCE = re.compile(r"^\s*(```|~~~)")
_RULE = re.compile(r"^\s*([-*_])(?:\s*\1){2,}\s*$")
_LIST_MARKER = re.compile(r"^\s*(?:>\s*)*(?:[-*+]|\d{1,3}[.)])\s+(?:\[[ xX]\]\s+)?")
_QUOTE_MARKER = re.compile(r"^\s*(?:>\s*)+")
_SENTENCE_END = re.compile(r"(?<=[^\s.])\.\s+(?=\S)|(?<=[!?。])\s+(?=\S)")
_MARKDOWN_LINK = re.compile(r"\[([^\]]*)\]\(([^)\s]+)[^)]*\)")
_URL = re.compile(r"https?://[^\s)>\]|`\"']+")
_HEX_COLOR = re.compile(r"#[0-9A-Fa-f]{6}(?![0-9A-Za-z])")
_SECTION_REFERENCE = re.compile(r"§\s*\d+(?:\.\d+)*")
_QUOTED = re.compile(r"`([^`]+)`|“([^”]+)”|\"([^\"]+)\"|‘([^’]+)’|「([^」]+)」")
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)*")
# 문서가 매긴 ID(FR-001, TASK-12)만 뜻한다. UTF-8·SHA-256 같은 기술 이름은 원문의 수치다.
_DOCUMENT_ID = re.compile(
    r"(?<![A-Za-z0-9])(?:"
    r"(?:BIZ|FR|NFR|DATA|SEC|AC|TASK|TEST|REL|ASR|ADR|SRC|CHG)-\d+"
    r"|[A-Z][A-Z0-9]*(?:-[A-Z][A-Z0-9]*)*-0\d+"
    r"|NFR-(?:PERF|A11Y)-\d+)"
)
_BASIS = r"(?:토대|기반|기준|바탕)"
_PLAN_REFERENCE = re.compile(
    # 확장자만 말하면(.docx 변환 앱) 제품 설명이므로 파일 이름이 있어야 한다.
    r"[0-9A-Za-z가-힣_)\]-]\.(?:md|markdown|txt|docx?|pdf|hwpx?)(?![0-9A-Za-z])"
    rf"|(?:기획|계획|명세|설계|요구사항)\s?(?:안|서|문서)\s?(?:을|를)?\s?{_BASIS}"
    rf"|(?:기획|계획|명세|설계|요구사항)\s?(?:을|를)?\s?{_BASIS}(?:으로|로)"
    rf"|(?:SRS|PRD)\s?(?:을|를)?\s?{_BASIS}"
    r"|(?:지금까지|앞서|이전에)\s?(?:나눈\s?)?(?:대화|논의|채팅)"
    rf"|(?:대화|논의|채팅)\s?(?:한|했던|된)\s?(?:내용|구상)?\s?(?:을|를)?\s?{_BASIS}"
    rf"|(?:대화|논의|채팅)\s?(?:내용|구상)\s?(?:을|를)?\s?{_BASIS}(?:으로|로)"
    r"|(?:대화|논의|채팅)\s?(?:을|를)?\s?(?:토대|바탕)(?:으로|로)"
    # '대화 기반으로 배우는 앱'은 제품 설명이므로 바로 만들라는 말이 이어질 때만 참조로 본다.
    r"|(?:대화|논의|채팅)\s?(?:을|를)?\s?(?:기반|기준)(?:으로|로)\s?"
    r"(?:만들|작성|진행|개발|구현|시작|생성|정리|문서)",
    flags=re.IGNORECASE,
)


class _Document(NamedTuple):
    """반영 위치를 찾을 때 항목마다 다시 계산하지 않도록 한 번만 나눈 문서."""

    lines: list[str]
    normalized: list[str]
    fenced: set[int]


def build_source_plan(origin: SourcePlanOrigin, path: str, content: str) -> SourcePlan:
    """본문을 빠짐없이 항목으로 나눈다. 형식 문제는 ``ValueError``로 알린다."""

    if origin is SourcePlanOrigin.CONVERSATION:
        _validate_conversation_plan(content)
    items = split_source_items(content)
    if not items:
        raise ValueError("기획안에 대조할 내용이 없습니다.")
    if len(items) > MAX_SOURCE_ITEMS:
        raise ValueError(
            f"기획안 항목이 {len(items)}개로 한도 {MAX_SOURCE_ITEMS}개를 넘습니다. "
            "제품·기능 단위로 나눠 각각 시작하세요."
        )
    return SourcePlan(
        origin=origin,
        path=path,
        sha256=hashlib.sha256(content.encode("utf-8")).hexdigest(),
        items=items,
    )


def references_source_plan(user_request: str) -> bool:
    """원본이 없다고 선언했지만 요청문이 기존 기획·대화를 가리키거나 그 자체로 긴지 확인한다."""

    return len(user_request) > MAX_IDEA_ONLY_REQUEST or bool(_PLAN_REFERENCE.search(user_request))


def split_source_items(content: str) -> list[SourcePlanItem]:
    """목록·표의 행·문장·코드 블록을 각각 한 항목으로 만든다.

    어떤 줄도 조용히 버리지 않는다. 제외하는 것은 빈 줄, 구분선, 표 머리글, 하위 내용이 있는 제목,
    그리고 작성 점검용인 ``대화 확인 목록`` 절뿐이다.
    """

    lines = content.splitlines()
    found: list[tuple[int, str, str]] = []
    headings: list[tuple[int, str]] = []
    empty_heading: tuple[int, str, str] | None = None
    ledger_level: int | None = None
    index = 0
    while index < len(lines):
        line = lines[index]
        number = index + 1
        heading = _HEADING.match(line)
        if heading:
            level, title = len(heading.group(1)), heading.group(2).strip()
            if empty_heading and level <= headings[-1][0]:
                found.append(empty_heading)
            empty_heading = None
            if ledger_level is not None and level <= ledger_level:
                ledger_level = None
            headings = [item for item in headings if item[0] < level]
            parents = " > ".join(item[1] for item in headings)
            headings.append((level, title))
            if ledger_level is None and CONVERSATION_LEDGER_SECTION in title:
                ledger_level = level
            elif ledger_level is None:
                empty_heading = (number, parents, title)
            index += 1
            continue
        if not line.strip() or _RULE.match(line):
            index += 1
            continue
        fence = _FENCE.match(line)
        if fence:
            end = index + 1
            while end < len(lines) and not lines[end].lstrip().startswith(fence.group(1)):
                end += 1
            texts = ["\n".join(lines[index + 1 : end]).strip()]
            index = end + 1
        elif _is_table_header(lines, index):
            index += 2
            continue
        else:
            texts = _line_texts(line)
            index += 1
        if ledger_level is not None:
            continue
        empty_heading = None
        section = " > ".join(item[1] for item in headings)
        found.extend((number, section, text) for text in texts if text)
    if empty_heading:
        found.append(empty_heading)
    return [
        SourcePlanItem(id=f"SRC-{position:03d}", line=number, section=section, text=text)
        for position, (number, section, text) in enumerate(found, start=1)
    ]


def required_literals(text: str) -> list[str]:
    """반영했다면 문서에 그대로 남아야 하는 수치·따옴표 문구·URL·색상값."""

    literals: list[str] = []
    urls: list[str] = []

    def keep_url(match: re.Match[str]) -> str:
        if match.group(2).lower().startswith(("http://", "https://")):
            urls.append(match.group(2))
        return match.group(1)

    remaining = _MARKDOWN_LINK.sub(keep_url, text)
    urls.extend(_URL.findall(remaining))
    remaining = _URL.sub(" ", remaining)
    literals.extend(urls)
    literals.extend(_HEX_COLOR.findall(remaining))
    for match in _QUOTED.finditer(remaining):
        literals.append(next(group for group in match.groups() if group is not None).strip())
    remaining = _SECTION_REFERENCE.sub(" ", _HEX_COLOR.sub(" ", _QUOTED.sub(" ", remaining)))
    # 문서 ID는 서버가 새로 매기므로 원본의 번호가 남아 있기를 요구하지 않는다.
    remaining = _DOCUMENT_ID.sub(" ", remaining)
    literals.extend(_NUMBER.findall(remaining))
    return list(dict.fromkeys(item for item in literals if item))


def evaluate_source_coverage(
    plan: SourcePlan,
    coverage: Mapping[str, SourceCoverage],
    files: Mapping[str, str],
) -> list[SourceCoverageItemStatus]:
    """모든 원본 항목의 처리 상태를 현재 후보 본문 기준으로 다시 계산한다."""

    # 문서는 호출 사이에 바뀔 수 있으므로 이번 호출 안에서만 재사용한다.
    @cache
    def document(path: str) -> _Document:
        return _parse_document(files[path])

    @cache
    def region(path: str, anchor: str) -> str:
        return _region(document(path), anchor)

    result = []
    for item in plan.items:
        entry = coverage.get(item.id)
        result.append(
            SourceCoverageItemStatus(
                id=item.id,
                line=item.line,
                section=item.section,
                text=item.text,
                disposition=entry.disposition if entry else None,
                locations=list(entry.locations) if entry else [],
                reason=entry.reason if entry else "",
                problem=_problem(item, entry, files, region),
            )
        )
    return result


def source_coverage_issues(
    plan: SourcePlan, statuses: list[SourceCoverageItemStatus], limit: int = 20
) -> list[str]:
    unresolved = [item for item in statuses if item.problem]
    if not unresolved:
        return []
    issues = [
        f"기획안({plan.path}) 항목 {len(statuses)}개 중 {len(unresolved)}개가 처리되지 않았습니다. "
        "documentation_source_coverage로 목록을 보고 문서를 보완한 뒤 "
        "documentation_record_source_coverage로 기록하세요."
    ]
    issues.extend(
        f"{item.id} (원본 {item.line}행): {item.problem} — {_shorten(item.text)}"
        for item in unresolved[:limit]
    )
    if len(unresolved) > limit:
        issues.append(f"그 밖에 {len(unresolved) - limit}개 항목이 더 있습니다.")
    return issues


def source_coverage_warnings(statuses: list[SourceCoverageItemStatus]) -> list[str]:
    """서버가 의미를 판단할 수 없는 처리 결과는 사용자에게 보이도록 알린다."""

    warnings = []
    for disposition in (
        SourceDisposition.CHANGED,
        SourceDisposition.DEFERRED,
        SourceDisposition.EXCLUDED,
    ):
        ids = [item.id for item in statuses if item.disposition is disposition]
        if ids:
            listed = ", ".join(ids[:20]) + (" …" if len(ids) > 20 else "")
            warnings.append(
                f"기획안 항목 {len(ids)}개를 `{disposition.value}` 처리했습니다. "
                f"완료 응답에서 내용과 사유를 사용자에게 알리세요: {listed}"
            )
    return warnings


def disposition_counts(statuses: list[SourceCoverageItemStatus]) -> dict[str, int]:
    return {
        disposition.value: sum(item.disposition is disposition for item in statuses)
        for disposition in SourceDisposition
    }


def render_source_coverage(plan: SourcePlan, statuses: list[SourceCoverageItemStatus]) -> str:
    """원문을 함께 남겨 보류·제외한 세부 내용도 이후 단계에서 볼 수 있게 한다."""

    counts = " · ".join(
        f"{name} {count}" for name, count in disposition_counts(statuses).items() if count
    )
    rows = [
        f"| {item.id} | {item.line} | {_cell(item.section)} | {_cell(item.text)} | "
        f"{item.disposition.value if item.disposition else ''} | "
        f"{_cell(', '.join(item.locations))} | {_cell(item.reason)} |"
        for item in statuses
    ]
    return "\n".join(
        [
            "# SOURCE_COVERAGE.md",
            "",
            "기획안 원본의 모든 항목을 어디에 옮겼는지 서버가 기록한 대조표다. 직접 고치지 않는다.",
            "",
            f"- 원본: `{plan.path}`",
            f"- 원본 SHA-256: `{plan.sha256}`",
            f"- 항목 {len(statuses)}개: {counts}",
            "",
            "| ID | 원본 행 | 원본 절 | 원문 | 처리 | 반영 위치 | 사유 |",
            "|---|---|---|---|---|---|---|",
            *rows,
            "",
        ]
    )


def _validate_conversation_plan(content: str) -> None:
    titles = [match.group(2) for line in content.splitlines() if (match := _HEADING.match(line))]
    missing = [name for name in CONVERSATION_SECTIONS if not any(name in title for title in titles)]
    if missing:
        raise ValueError(
            "대화로 만든 기획안에는 확정·보류·제외·미정·대화 확인 목록 제목이 모두 필요합니다. "
            "해당 내용이 없으면 '없음'으로 적으세요. 빠진 제목: " + ", ".join(missing)
        )
    rows = _ledger_rows(content)
    if not rows:
        raise ValueError(
            "`대화 확인 목록`에는 사용자 발언을 순서대로 한 행씩 적은 표"
            "(번호 | 사용자 발언 | 기획안 반영 위치)가 필요합니다."
        )
    if any(len(row) < 3 or not all(row) for row in rows):
        raise ValueError(
            "`대화 확인 목록`의 모든 행에 번호, 사용자 발언, 기획안 반영 위치를 채우세요. "
            "기획과 무관한 발언은 반영 위치에 '기획 무관'으로 적습니다."
        )


def _ledger_rows(content: str) -> list[list[str]]:
    rows: list[list[str]] = []
    level: int | None = None
    lines = content.splitlines()
    for index, line in enumerate(lines):
        heading = _HEADING.match(line)
        if heading:
            if CONVERSATION_LEDGER_SECTION in heading.group(2):
                level = len(heading.group(1))
            elif level is not None and len(heading.group(1)) <= level:
                level = None
            continue
        if level is None or not _is_table_row(line) or _is_divider(line):
            continue
        if not _is_table_header(lines, index):
            rows.append(_table_cells(line))
    return rows


def _line_texts(line: str) -> list[str]:
    if not _is_table_row(line):
        text = _QUOTE_MARKER.sub("", _LIST_MARKER.sub("", line)).strip()
        return _sentences(text)
    cells = [cell for cell in _table_cells(line) if cell]
    if not cells:
        return []
    label, values = cells[0], cells[1:]
    details = [sentence for cell in values for sentence in _sentences(cell)]
    if len(details) <= len(values):
        return [" | ".join(cells)]
    return [f"{label} | {detail}" for detail in details]


def _sentences(text: str) -> list[str]:
    return [part.strip() for part in _SENTENCE_END.split(text) if part.strip(" .")]


def _is_table_row(line: str) -> bool:
    stripped = line.strip()
    return len(stripped) > 1 and stripped.startswith("|") and stripped.endswith("|")


def _table_cells(line: str) -> list[str]:
    inner = line.strip()[1:-1]
    return [cell.strip().replace("\\|", "|") for cell in re.split(r"(?<!\\)\|", inner)]


def _is_divider(line: str) -> bool:
    return _is_table_row(line) and all(re.fullmatch(r":?-+:?", cell) for cell in _table_cells(line))


def _is_table_header(lines: list[str], index: int) -> bool:
    return (
        index + 1 < len(lines)
        and _is_table_row(lines[index])
        and not _is_divider(lines[index])
        and _is_divider(lines[index + 1])
    )


def _problem(
    item: SourcePlanItem,
    entry: SourceCoverage | None,
    files: Mapping[str, str],
    find_region: Callable[[str, str], str],
) -> str | None:
    if entry is None:
        return "처리 기록 없음"
    if not entry.locations:
        return None
    regions = []
    for location in entry.locations:
        path, _, anchor = location.partition("#")
        if path not in files:
            return f"반영 위치의 문서가 없음: {path}"
        region = find_region(path, anchor)
        if not region:
            return f"문서에서 반영 위치를 찾을 수 없음: {location}"
        regions.append(region)
    if entry.disposition is SourceDisposition.CHANGED:
        return None
    text = "\n".join(regions)
    normalized, numbers = _normalize(text), _numbers(text)
    missing = [
        literal
        for literal in required_literals(item.text)
        if not (
            _number(literal) in numbers
            if _NUMBER.fullmatch(literal)
            else _normalize(literal) in normalized
        )
    ]
    if missing:
        return "반영 위치에 없는 수치·문구: " + ", ".join(missing)
    words = _key_words(item.text)
    absent = [word for word in words if not _has_word(word, normalized)]
    if len(absent) * 2 > len(words):
        return "반영 위치에서 원문 내용을 확인할 수 없음: " + ", ".join(absent[:8])
    return None


def _parse_document(content: str) -> _Document:
    lines = content.splitlines()
    return _Document(lines, [_normalize(line) for line in lines], _fenced_indexes(lines))


def _region(document: _Document, anchor: str) -> str:
    """anchor(FR-001 같은 ID나 절 제목)가 적힌 행과 그 하위 내용만 모은다.

    문서 전체를 근거로 인정하면 다른 기능의 같은 숫자로도 통과하므로 범위를 좁힌다.
    """

    wanted = _normalize(anchor)
    if len(wanted) < 2:
        return ""
    pattern = re.compile(rf"(?<![0-9a-z가-힣]){re.escape(wanted)}(?![0-9a-z])")
    lines, normalized, fenced = document
    collected: list[str] = []
    for index, line in enumerate(lines):
        # 정규식보다 빠른 포함 여부로 대부분의 행을 먼저 거른다.
        if wanted not in normalized[index] or not pattern.search(normalized[index]):
            continue
        collected.append(line)
        heading = None if index in fenced else _HEADING.match(line)
        if heading and len(heading.group(1)) > 1:
            collected.extend(_section_lines(lines, index, len(heading.group(1)), fenced))
        elif not heading and not _is_table_row(line):
            collected.extend(_continued_lines(lines, index, fenced))
    return "\n".join(collected)


def _fenced_indexes(lines: list[str]) -> set[int]:
    """코드 블록에 속한 행. 그 안의 ``# 주석``은 제목이 아니다."""

    fenced: set[int] = set()
    marker: str | None = None
    for index, line in enumerate(lines):
        if marker is None:
            opening = _FENCE.match(line)
            if opening:
                marker = opening.group(1)
                fenced.add(index)
            continue
        fenced.add(index)
        if line.lstrip().startswith(marker):
            marker = None
    return fenced


def _section_lines(lines: list[str], index: int, level: int, fenced: set[int]) -> list[str]:
    body = []
    for position, line in enumerate(lines[index + 1 :], start=index + 1):
        heading = None if position in fenced else _HEADING.match(line)
        if heading and len(heading.group(1)) <= level:
            break
        body.append(line)
    return body


def _continued_lines(lines: list[str], index: int, fenced: set[int]) -> list[str]:
    own_indent = _indent(lines[index])
    body: list[str] = []
    after_blank = False
    for position, line in enumerate(lines[index + 1 :], start=index + 1):
        if not line.strip():
            after_blank = True
            continue
        nested = _indent(line) > own_indent
        is_heading = position not in fenced and _HEADING.match(line)
        if is_heading or (not nested and (after_blank or _LIST_MARKER.match(line))):
            break
        if _is_table_row(line) and not nested:
            break
        body.append(line)
        after_blank = False
    return body


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip())


def _key_words(text: str) -> list[str]:
    plain = _URL.sub(" ", _MARKDOWN_LINK.sub(r"\1", text))
    return list(dict.fromkeys(re.findall(r"[가-힣]{2,}|[A-Za-z]{3,}", plain)))


def _has_word(word: str, normalized: str) -> bool:
    """조사·어미 차이는 허용한다(최대 두 글자)."""

    folded = word.casefold()
    shortest = max(2, len(folded) - 2) if folded[0] >= "가" else len(folded)
    return folded[:shortest] in normalized


def _normalize(text: str) -> str:
    return " ".join(re.sub(r"[`*\\]", "", text).split()).casefold()


def _numbers(text: str) -> set[str]:
    """FR-001 같은 문서 ID의 숫자는 원문의 수치로 인정하지 않는다."""

    return {_number(value) for value in _NUMBER.findall(_DOCUMENT_ID.sub(" ", text))}


def _number(value: str) -> str:
    return value.replace(",", "").lstrip("0") or "0"


def _cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|")


def _shorten(text: str, limit: int = 80) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= limit else flat[: limit - 1] + "…"
