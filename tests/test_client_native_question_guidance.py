"""클라이언트별 native 질문 안내가 공통 Wizard 계약을 유지하는지 검증한다."""

from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_CLAUDE_SKILL = "integrations/claude/plugin/skills/mvpmcp/SKILL.md"


def test_native_question_guidance_keeps_choice_other_and_batch_contracts() -> None:
    integrations = {
        "integrations/codex/SKILL.md": "request_user_input",
        _CLAUDE_SKILL: "AskUserQuestion",
        "integrations/gemini/GEMINI.md": "ask_user",
        "integrations/antigravity/SKILL.md": "ask_question",
    }
    required_contracts = (
        "visible_when",
        "max_selections",
        "allow_other=true",
        "기타 자유 입력",
        '"other_text"',
        "documentation_submit_adaptive_wizard_answers",
        "선택지 2~4개",
        "maintenance_kind",
    )
    # Claude Code AskUserQuestion은 한 번에 4문항·선택지 4개라 서버 선택지를 그대로 넣는다.
    # 한도를 조사하지 않은 다른 호스트는 기존 3개 묶음·다음 선택지 규칙을 유지한다.
    host_specific = {
        _CLAUDE_SKILL: ("최대 4문항", "1:1", "4개씩 나눈"),
    }
    paged = ("1~3개씩", "다음 선택지")

    for relative, native_tool in integrations.items():
        content = (_ROOT / relative).read_text(encoding="utf-8")
        assert native_tool in content, f"native 질문 도구 안내 누락: {relative}"
        assert "ui://" not in content, f"제거된 MCP 앱 안내가 남음: {relative}"
        for required in required_contracts + host_specific.get(relative, paged):
            assert required in content, f"{required} 안내 누락: {relative}"


def test_plugin_skill_serves_claude_codex_and_antigravity() -> None:
    # Codex는 Claude 플러그인을 자동으로 가져오고, 설치 스크립트도 이 한 벌을 복사한다.
    content = (_ROOT / _CLAUDE_SKILL).read_text(encoding="utf-8")

    for tool in ("AskUserQuestion", "request_user_input", "ask_question"):
        assert tool in content, f"겸용 스킬에 질문 도구 누락: {tool}"
    for contract in (
        "/plan",
        "Shift+Tab",
        "스킬은 모드를 전환할 수 없다",
        "PLEASE IMPLEMENT THIS PLAN",
    ):
        assert contract in content
    assert "# mvp-mcp 문서 패키지 생성 — Claude Code·Codex·Antigravity 겸용" in content
    assert "$mvpmcpprototype" in content


def test_codex_plan_mode_surveys_with_preview_and_saves_on_plan_execution() -> None:
    from mvp_mcp.presentation.prompts.workflow import SERVER_INSTRUCTIONS, WORKFLOW_INSTRUCTIONS

    content = (_ROOT / _CLAUDE_SKILL).read_text(encoding="utf-8")
    for contract in (
        "## Codex: Plan 모드 설문 → 계획 실행 저장",
        "documentation_preview_adaptive_wizard",
        "JSON 블록 하나",
        "새 질문을 하지 말고 중단",
        "문서 패키지를 저장하라는 승인으로만",
    ):
        assert contract in content, f"Codex Plan 경로 안내 누락: {contract}"
    for text in (SERVER_INSTRUCTIONS, WORKFLOW_INSTRUCTIONS):
        assert "documentation_preview_adaptive_wizard" in text


def test_codex_guidance_requires_plan_before_starting_a_run() -> None:
    content = (_ROOT / "integrations/codex/SKILL.md").read_text(encoding="utf-8")

    assert "/plan" in content
    assert "Wizard Run을 만들지 말고" in content
    assert "스킬은 모드를 전환할 수 없다" in content


def test_default_document_save_guidance_separates_product_code_implementation() -> None:
    integrations = {
        "integrations/codex/SKILL.md": "request_user_input",
        _CLAUDE_SKILL: "AskUserQuestion",
        "integrations/gemini/GEMINI.md": "ask_user",
        "integrations/antigravity/SKILL.md": "ask_question",
    }
    required_contracts = (
        "safe_auto_apply",
        ".mvpmcp/<spec_id>/",
        "문서 패키지 저장 완료 (.mvpmcp에 문서만 생성됨)",
        "제품 코드 구현 여부를 자동으로 묻지 않는다",
        "MVP 제품 코드 구현 시작",
        "문서 후보 저장 완료 (코드 구현 없음)",
    )

    for relative, native_tool in integrations.items():
        content = (_ROOT / relative).read_text(encoding="utf-8")
        assert native_tool in content, f"후속 의도 확인 도구 안내 누락: {relative}"
        for required in required_contracts:
            assert required in content, f"{required} 안내 누락: {relative}"

    codex = (_ROOT / "integrations/codex/SKILL.md").read_text(encoding="utf-8")
    assert "PLEASE IMPLEMENT THIS PLAN" in codex


def test_candidate_save_guidance_uses_server_tool_and_exact_retries() -> None:
    for relative in (
        "integrations/codex/SKILL.md",
        _CLAUDE_SKILL,
        "integrations/gemini/GEMINI.md",
        "integrations/antigravity/SKILL.md",
    ):
        content = (_ROOT / relative).read_text(encoding="utf-8")
        for contract in (
            "documentation_write_candidate_file",
            "expected_file_sha256",
            "candidate_files",
            "idempotency_key",
            "pending_candidate_write",
            "원래 모든 입력과 같은 key",
            "셸 권한 상승은 사용하지 않는다",
            "status → validate → preview",
        ):
            assert contract in content, f"후보 저장 계약 누락: {relative}: {contract}"


def test_client_guidance_leaves_prototype_to_separate_skill() -> None:
    from mvp_mcp.presentation.prompts.workflow import SERVER_INSTRUCTIONS, WORKFLOW_INSTRUCTIONS

    integrations = (
        "integrations/codex/SKILL.md",
        _CLAUDE_SKILL,
        "integrations/gemini/GEMINI.md",
        "integrations/antigravity/SKILL.md",
    )
    for relative in integrations:
        content = (_ROOT / relative).read_text(encoding="utf-8")
        for required in (
            "문서 반영 후 별도 스킬",
            "시제품에 관여하지 않는다",
            "`prototype/index.html`을 만들지 않고",
            "`docs/*.md`를 방안 삼아",
            "명시적으로 실행할 때만",
        ):
            assert required in content, f"{required} 안내 누락: {relative}"
        for removed in (
            "prototype_brief",
            "skill_guide",
            "시제품 없이 진행",
            "시제품이 먼저다",
            "prototype_visual_check",
            "design_color_choice",
            "design_visual_tone",
            "design_web_behavior",
            "mvpdesign_instruction",
            "1~10절은 제품별 핵심 표준",
        ):
            assert removed not in content, f"이전 디자인 안내가 남음: {relative}: {removed}"
    claude = (_ROOT / _CLAUDE_SKILL).read_text(encoding="utf-8")
    assert "`/mvpmcp:mvpmcpprototype`" in claude
    for text in (SERVER_INSTRUCTIONS, WORKFLOW_INSTRUCTIONS):
        assert "prototype_brief" not in text
        assert "prototype_visual_check" not in text
        assert "/mvpmcp:mvpmcpprototype" in text
        assert "시제품" in text


def test_client_guidance_skips_questions_fixed_by_request() -> None:
    from mvp_mcp.presentation.prompts.workflow import SERVER_INSTRUCTIONS, WORKFLOW_INSTRUCTIONS

    integrations = (
        "integrations/codex/SKILL.md",
        _CLAUDE_SKILL,
        "integrations/gemini/GEMINI.md",
        "integrations/antigravity/SKILL.md",
    )
    for relative in integrations:
        content = (_ROOT / relative).read_text(encoding="utf-8")
        for required in ("명시된 사실만", "from_request=true", "prefilled_summary", "other_text"):
            assert required in content, f"{required} 안내 누락: {relative}"
        assert "선택지 값만, 예" not in content, f"구 미리 채우기 안내가 남음: {relative}"
    for text in (SERVER_INSTRUCTIONS, WORKFLOW_INSTRUCTIONS):
        assert "from_request=true" in text
        assert "prefilled_summary" in text


def test_candidate_technology_stack_guidance_uses_shared_server_contract() -> None:
    for relative in (
        "integrations/codex/SKILL.md",
        _CLAUDE_SKILL,
        "integrations/antigravity/SKILL.md",
    ):
        content = (_ROOT / relative).read_text(encoding="utf-8")
        for guidance in (
            "technology_stack_table",
            "documentation_wizard_run_status(run_id)",
            "markdown_header",
            "allowed_evidence_statuses",
            "issues",
            "같은 Run에서 해당 파일만",
            "이전 서버의 응답에 필드가 없어도",
        ):
            assert guidance in content, relative
        assert "| 분류 | 기술·버전 |" not in content


def test_skills_share_one_planning_source_contract() -> None:
    heading = "## 기획안 원본 확정과 대조\n"
    sections = []
    for relative in (
        "integrations/codex/SKILL.md",
        _CLAUDE_SKILL,
        "integrations/antigravity/SKILL.md",
    ):
        content = (_ROOT / relative).read_text(encoding="utf-8")
        assert content.count(heading) == 1, relative
        assert "1a. **기획안 원본 확정:**" in content, relative
        sections.append(content.split(heading, 1)[1].split("\n## ", 1)[0].strip())

    assert len(set(sections)) == 1, "세 스킬의 기획안 절이 서로 다름"
    for contract in (
        "새로 만들거나 확인 질문을 하지 않고 그 파일을 원본으로 쓴다",
        "docs/PRODUCT_PLAN.md",
        "덮어쓰지 않고",
        "**1회만** 묻는다",
        "처음부터 끝까지 다시 읽는다",
        "`user_request`에는 요청 요지와 원본 파일 경로",
        "`## 대화 확인 목록`",
        "사용자 발언을 처음부터 순서대로 한 행씩",
        "source_plan_origin",
        "documentation_source_coverage",
        "documentation_record_source_coverage",
        "먼저 후보 문서를 보완한다",
        "`unresolved_count`가 0일 때만",
    ):
        assert contract in sections[0], f"기획안 원본 계약 누락: {contract}"


def test_codex_plan_mode_carries_full_planning_source_to_execution() -> None:
    content = (_ROOT / _CLAUDE_SKILL).read_text(encoding="utf-8")
    codex = content.split("## Codex: Plan 모드 설문 → 계획 실행 저장\n", 1)[1]
    plan, execution = codex.split("2. **계획 실행(기본 모드, 질문 없음)**", 1)

    assert "`기획안 원문` 절" in plan and "요약 금지" in plan
    assert "`source_plan_origin`, `source_plan_path`" in plan
    assert execution.index("먼저 그 경로에 그대로 저장") < execution.index(
        "documentation_start_adaptive_wizard"
    )


def test_server_guidance_requires_planning_source_and_coverage_check() -> None:
    from mvp_mcp.presentation.prompts.workflow import SERVER_INSTRUCTIONS, WORKFLOW_INSTRUCTIONS

    for text in (SERVER_INSTRUCTIONS, WORKFLOW_INSTRUCTIONS):
        for contract in (
            "기획안 원본",
            "새로 만들지",
            "docs/PRODUCT_PLAN.md",
            "1회만 확인",
            "대화 확인 목록",
            "source_plan_origin",
            "documentation_record_source_coverage",
            "서버가 검증·반영을 거부",
        ):
            assert contract in text, f"서버 기획안 안내 누락: {contract}"


def test_new_document_run_requires_explicit_command() -> None:
    """명령 없는 일반 요청으로 mvp-mcp가 시작되지 않도록 세 안내가 같은 조건을 둔다."""
    from mvp_mcp.main import build
    from mvp_mcp.presentation.prompts.workflow import SERVER_INSTRUCTIONS

    server = build()
    assert server.instructions == SERVER_INSTRUCTIONS
    assert "문서화 요청은 documentation_start_adaptive_wizard" not in SERVER_INSTRUCTIONS
    assert "시작·미리보기 도구를 호출하지 말고" in SERVER_INSTRUCTIONS

    tools = {tool.name: tool.description or "" for tool in server._tool_manager.list_tools()}
    for text in (
        SERVER_INSTRUCTIONS,
        tools["documentation_start_adaptive_wizard"],
        tools["documentation_preview_adaptive_wizard"],
    ):
        assert "/mvpmcp" in text and "$mvpmcp" in text
        assert "직접 입력했" in text and "때만" in text
