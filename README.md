# mvp-mcp — Human–AI 협업 문서 패키지 생성기

사용자의 제품 아이디어를 MCP 클라이언트 호스트가 표시할 수 있는 구조화 질문 schema로 구체화하고, 모델이 작성한 Run 전용 후보 문서를 검증·미리보기한
뒤 불변 `write_policy`에 따라 구현·테스트·운영용 저장소 문서를 `.mvpmcp/`에 안전하게 반영하는 MCP
서버다.

이 저장소의 문서 계약은
`HUMAN_AI_REPOSITORY_DOCUMENTATION_GUIDE.md`를 유일한 기준으로 삼는다. 과거 6문서
계약이나 별도 보조 계획서는 생성 규칙의 근거로 사용하지 않는다.

```text
아이디어
→ 1차 적응형 질문 schema → UI capability가 있는 클라이언트 호스트
→ 요청·저장소·1차 답변 분석
→ 2차 맞춤 질문 schema → UI capability가 있는 클라이언트 호스트
→ Run-scoped requirements → architecture → delivery 계약
→ documentation_write_candidate_file로 <output>/runs/<run_id>/candidate/ 후보 저장
→ candidate revision 검증
→ 변경 미리보기
→ 기본 safe_auto_apply | 명시적 generate_only | manual_apply 정책 처리
→ <project_root>/.mvpmcp/<spec_id>/ 원자적 적용(기본 문서 저장)
```

## 서비스 흐름 v2 (2026-11-16)

MVP·도구 용어에 익숙하지 않은 사람도 끝까지 답할 수 있게 설문을 바꾸고, 반영 뒤 구현 단계까지
같은 Run으로 이어지게 했다.

| 단계 | 사용자 경험 | 서버 계약 |
|---|---|---|
| 1차 설문 | 쉬운 말·고르기 위주, “모르겠어요” 허용, 만들 것·쓰는 곳·분야 복수 선택 | `option_labels`·`exclusive_options`·`default`·`required_unless`·`ai_fill_when_empty`, `suggested_answers`, `ai_inferred` 기록 |
| 2차 설문 | AI가 만든 보기, AI가 채운 내용 확인, 첫 버전 기능 개수 제한 없음 | `design_question_guidance`·`required_design_question_ids`, `confirm_*` 필수, 2차 3~10개, `scope_advice`(6개 이상) |
| 질문 방식 | 클라이언트 자체 질문 UI(Claude Code `AskUserQuestion` 등)로 한 번에 최대 4문항·선택지 최대 4개 | 선택형 문항 선택지 2~4개(`design_must_features`만 예외), 기타 입력 키워드 해석, 1차 `revise`(2차 열리기 전까지) |
| 요청 확정값 생략 | “안드로이드 날씨앱”처럼 요청에 명시된 작업 유형·종류·사용 환경·분야는 묻지 않고 시작 시 요약 한 줄로 확인 | `suggested_answers`(선택지 값 또는 `{selected, other_text}`) → 문항 `from_request`·`default_other_text`, 시작 응답 `prefilled_summary`, 답이 빠지면 서버가 채우고 AI 추정(`default`) 기록 |
| 시제품 | 문서 반영 뒤 사용자가 `/mvpmcp:mvpmcpprototype`(플러그인 스킬)를 실행해 반영된 `docs/*.md`를 방안으로 시제품을 만든다. mvp-mcp는 색·분위기·레이아웃·시제품에 관여하지 않음 | 서버 흐름에 시제품 단계 없음, 결과는 `outputs/`(스킬 기본값) |
| 문서 검토 | 반영 결과 확인, 루트 AGENTS.md 연결 블록 미리보기·동의 후 반영 | `implementation_link_root_agents` |
| 구현 | AI가 작업 단위 명세만 받고 실제 TEST 결과를 기록 | `implementation_next_task`·`implementation_task_context`·`implementation_record_evidence`, `spec://runs/{run_id}/trace` |

- MCP 앱 질문·검토 화면(`ui://`)은 Claude Code와 Claude 데스크톱 Chat 모두에서 표시되지 않아 제거했다(2026-11-16). 질문은 항상 클라이언트 자체 질문 UI로 진행한다.
- 선택지를 4개로 줄이며 기타로 옮긴 값(PC 프로그램·메신저·현장 기기, 개발자 도구, 소통·콘텐츠·교육·돈·기록 분야)은 기타 입력의 키워드로 기존 분류 코드를 복원한다.
- 이전 Run의 문자열 답변(`goal`·`mvp_scope`·단일 `primary_surface` 등)은 `IntakeView`가 그대로 해석한다.

## 핵심 원칙

- 사람과 AI의 지속 협업을 기본 전제로 하며 협업 여부는 묻지 않는다.
- `FR/AC → TASK → TEST` 연결과 실제 실행 증거를 검증한다.
- 테스트를 실행하지 않았으면 `NOT RUN`으로 기록하며 임의로 `PASS` 처리하지 않는다.
- 후보 문서는 2차 제출 뒤 별도 생성 승인 없이 즉시 작성한다.
- `write_policy`를 생략하면 기본 `safe_auto_apply`가 고정되며, 1차 native 질문은 저장 방식을 묻지 않는다.
  충돌이 없으면 문서만 `<project_root>/.mvpmcp/<spec_id>/`에 자동 반영한다.
- 다른 Run 폴더와 기존 `.mvpmcp` 루트 파일은 경로가 겹치지 않아 덮어쓰지 않는다. 같은 Run 폴더의
  unmanaged 파일도 충돌로 처리한다. Git이 바꾼 줄바꿈(LF·CRLF) 차이만 있는 파일은 충돌로 보지 않는다.
- 서버는 디자인 파일(MVPDESIGN·토큰·서버 시제품·REVIEW)과 시제품을 만들지 않는다. 시제품은 문서 반영 뒤
  별도 스킬 `/mvpmcp:mvpmcpprototype`로 만든다. 프로토타입은 설명용이며 Markdown 문서가 SSOT다.

## 설치와 실행

준비물은 git과 [uv](https://docs.astral.sh/uv/)다(Python 3.11 이상은 uv가 준비한다). 클론한 폴더에서 한 줄로
설치한다. 설치된 서비스(Claude Code·데스크톱 Code 탭, Codex, Antigravity)를 찾아 서버 등록과 스킬 설치를 한다.

```bash
git clone https://github.com/PEANUTBUTTER1001/mvp-mcp.git
cd mvp-mcp
uv run scripts/install.py
```

루트의 실행 파일로도 같은 설치를 한다(옵션도 그대로 전달).

| OS | 실행 |
|---|---|
| Windows | 탐색기에서 `install.cmd` 더블클릭, 또는 터미널에서 `install.cmd` |
| macOS·Linux·Git Bash | `./install.sh` |

| 서비스 | 서버 등록 | 스킬 |
|---|---|---|
| Claude Code | `claude mcp add mvp-mcp -s user` | 플러그인 `mvpmcp@mvpmcp-local`(마켓 등록·설치, 다시 실행하면 update) |
| Codex | `~/.codex/config.toml`의 `[mcp_servers.mvp-mcp]` | `~/.codex/skills/mvpmcp`, `mvpmcpprototype` |
| Antigravity | `~/.gemini/config/mcp_config.json`(없으면 `~/.gemini/antigravity/`) | 설정 파일 옆 `skills/mvpmcp`, `mvpmcpprototype` |

- 스킬은 세 서비스 공통 겸용 한 벌(`integrations/claude/plugin/skills/`)이다. 클라이언트별 질문 도구(Claude Code `AskUserQuestion`, Codex `request_user_input`, Antigravity `ask_question`)를 스킬이 골라 쓴다. Codex는 질문 도구가 **Plan 모드**(`/plan` 또는 `Shift+Tab`)에서만 생기므로 Plan 모드를 켠 뒤 `$mvpmcp`로 시작한다. Codex가 Claude 플러그인을 자동으로 가져오면(`config.toml`에 `mvpmcp@mvpmcp-local`) 설치 스크립트는 `~/.codex/skills/`에 사본을 만들지 않는다(중복 방지). 스킬을 고치면 `plugin.json`의 `version`을 올려야 Codex가 가져온 사본이 갱신된다.
- 다시 실행하면 갱신한다(`git pull` 뒤 `uv run scripts/install.py`). 이미 등록된 서버는 건너뛰며, Claude 데스크톱
  설정에 mvp-mcp가 있으면 Claude Code 서버 등록도 건너뛴다.
- 설정 파일은 고치기 전에 `<파일>.bak-<시각>`으로 백업하고 항목을 추가만 한다. 읽을 수 없는 설정 파일은 고치지
  않고 실패로 보고한다.
- 옵션: `--host claude|codex|antigravity`(대상 지정, 반복 가능), `--dry-run`(미리보기), `--no-server`(스킬만).
- 설치 뒤 사용 중인 앱을 재시작한다.

개발과 직접 실행:

```powershell
uv sync --group dev
uv run mvp-mcp
```

수동 등록이 필요한 stdio MCP 클라이언트(예: Claude Desktop Chat)에는 다음과 같이 등록한다.

```json
{
  "mcpServers": {
    "mvp": {
      "command": "uv",
      "args": ["--directory", "C:/path/to/mvp-mcp", "run", "mvp-mcp"]
    }
  }
}
```

### Claude Code 플러그인 (mvpmcp)

저장소 루트의 `.claude-plugin/marketplace.json`(마켓 `mvpmcp-local`)이 `integrations/claude/plugin/` 플러그인
`mvpmcp`를 제공한다. 스킬 두 개를 담고, mvp-mcp 서버는 담지 않는다(`.mcp.json` 없음, 서버는 설치 스크립트나 위 수동 등록을 사용).

| 스킬 | 명령 | 역할 |
|---|---|---|
| `mvpmcp` | `/mvpmcp:mvpmcp <아이디어>` | 설문 → 후보 문서 작성·검증·반영까지. 시제품은 만들지 않고 아래 스킬을 안내. 명시 호출 전용(`disable-model-invocation`) |
| `mvpmcpprototype` | `/mvpmcp:mvpmcpprototype [문서 경로]` | 가장 최근 `.mvpmcp/*/docs/*.md`(또는 지정 경로)를 방안으로 프로토타입 스킬 원문대로 단일 HTML을 `outputs/`에 생성. 명시 호출 전용(`disable-model-invocation`) |

문서 생성은 사용자가 `/mvpmcp:mvpmcp`(Codex·Antigravity는 `$mvpmcp`, Gemini는 `/mvpmcp`)를 직접 입력했을 때만
시작한다. 명령 없는 일반 요청에는 AI가 mvp-mcp를 시작하지 않도록 스킬 설정, 서버 지침, 시작·미리보기 도구 설명에
같은 조건을 둔다. 서버는 명령 입력 여부를 직접 확인할 수 없으므로 도구 호출 자체를 차단하지는 않는다.

설치는 위 `uv run scripts/install.py`가 처리한다. 수동으로 하려면:

```bash
claude plugin marketplace add C:/path/to/mvp-mcp
claude plugin install mvpmcp@mvpmcp-local
```

- 설치 뒤 구버전 스킬을 정리한다: 개인 스킬 `~/.claude/skills/mvpmcp`(삭제된 `ask_web_survey` 등을 호출)와
  claude.ai에 올린 `mvpmcp` 스킬(Claude Code에 `mvpmcp:mvpmcp`로 동기화되어 플러그인 명령과 이름이 겹침).
- 검증: `claude plugin validate integrations/claude/plugin`, `claude plugin validate .`.
- `mvpmcpprototype` 본문은 `~/.claude/skills/prototype/SKILL.md` 원문을 그대로 옮긴 것이다. 원문을 고치면
  플러그인 사본도 함께 갱신한다.

## 권장 워크플로

1. `documentation_start_adaptive_wizard(phase="intake")`에 아이디어, 절대 프로젝트 루트와 작업별
   `request_key`를 전달한다. Tool은 1차 `questions` schema를 즉시 반환한다. `source_plan_origin`은 필수다:
   기획안 파일은 `file`, 대화를 정리해 저장한 기획안은 `conversation`(둘 다 `source_plan_path` 포함), 한 줄 아이디어는
   `none`. 등록한 기획안은 항목별로 나뉘며, 처리 기록이 없거나 원문의 수치·문구가 문서에 없으면 검증·반영이 거부된다.
   통과하면 원문과 처리 결과가 `docs/SOURCE_COVERAGE.md`에 함께 저장된다.
2. 질문 UI capability가 있는 클라이언트 호스트는 반환된 질문을 묶음(Claude Code 최대 4문항, Codex·Antigravity 1~3문항)으로 표시하고, 확정 답을 같은
   `run_id`와 `phase="intake"`의 `documentation_submit_adaptive_wizard_answers`에 한 번 제출한다. Codex는
   사용자가 먼저 `/plan` 또는 `Shift+Tab`으로 Plan 모드를 켜 `request_user_input`을 사용할 수 있어야 한다.
   현재 확인된 Codex Desktop Default 모드는 이 native form UI를 제공하지 않는다. Claude·Gemini·Antigravity도
   각자의 native 질문 Tool과 기타 자유 입력 capability를 사전 확인해야 한다. 지원하지 않는 호스트에서는 새 Run,
   브라우저·채팅 텍스트 질문으로 우회하지 않는다.
3. 1차 답변과 저장소 근거를 분석해 같은 `run_id`의 `phase="design"` 호출에 3~10개 맞춤 질문을
   제공하고, 같은 native UI → 제출 흐름으로 2차 답변을 저장한다. 2차 제출의 `DRAFT_READY`와
   `candidate_root`를 받으면 최초 요청·두 단계 답변·저장소 근거를
   바탕으로 먼저 `documentation_update_candidate_requirements` →
   `documentation_update_candidate_architecture` → `documentation_update_candidate_delivery`를 호출한다.
   각 호출은 최신 `expected_run_version`을 사용하며, 반환된 `candidate_lifecycle`을 바탕으로 본문을 작성하고
   `documentation_write_candidate_file`로 한 파일씩 저장한다. 후보 폴더에 쓰기 위한 셸 권한 상승은
   사용하지 않는다. 이 단계에서 추가 채팅 질문이나 생성 승인을 요구하지 않는다.
4. `documentation_package_status(run_id)`로 구조화 `candidate_lifecycle`, `candidate_sync_required`,
   서버가 계산한 `current_candidate_revision`, 최신 `run_version`, 파일별 `candidate_files` 해시와
   `pending_candidate_write`를 읽는다. 구조화 계약을 바꾼 뒤에는
   candidate Markdown을 갱신하지 않은 상태로 검증할 수 없다.
5. `documentation_validate_package(run_id, run_version, candidate_revision)`로 문서 프로파일, 전체
   계약 목차, `FR/AC → TASK → TEST → REL` 최소 추적성, 경로·UTF-8 규칙을 검증한다.
6. 반환된 version으로 `documentation_preview_package`를 호출해 CREATE/UPDATE/KEEP/CONFLICT/STALE을
   만든다. 기본 `safe_auto_apply`는 충돌이 없을 때 이 단계에서 `<project_root>/.mvpmcp/<spec_id>/`에
   문서만 내부 반영한다.
7. 명시적 `generate_only`만 candidate와 preview를 결과로 제공하고, `manual_apply`만 별도 반영 요청 때
   `documentation_apply_package`를 호출한다. 완료 뒤 제품 코드 구현 여부를 자동으로 묻지 않는다.
   `documentation_package_status`는 재시작 뒤에도 candidate revision·preview binding·Run 전용 manifest 상태를 보여준다.

`documentation_start`, `answer_question`, `documentation_validate`, `documentation_preview`,
`documentation_apply`, `documentation_register_requirements`, `documentation_register_architecture`,
`documentation_register_delivery`, `documentation_record_test_run`, `documentation_record_release`은 기존
spec_id 경로의 Tool이며 이번 breaking release에서 **제거 완료**됐다. 구형 이름은 MCP에서 찾을 수 없으므로,
새 작업은 adaptive 시작·답변 제출·Run-scoped candidate lifecycle·package Tool만 사용한다.
`documentation_wizard_run_status`는 native 질문 단계가 중단된 뒤 Run 상태와 현재 질문 schema
(`INTAKE_OPEN`의 `intake_questions`, `DESIGN_OPEN`의 `design_questions`)를 읽기 전용으로 복구한다.

## 공개 Tool 분류

공개 Tool은 20개다(`prototype_visual_check`는 2026-11-17 제거).

| 분류 | 개수 | Tool |
|---|---:|---|
| 설문 진행·상태 | 3 | `documentation_start_adaptive_wizard`, `documentation_submit_adaptive_wizard_answers`, `documentation_wizard_run_status` |
| 설문 미리보기(저장 없음) | 1 | `documentation_preview_adaptive_wizard` |
| 후보 계약·기록 | 5 | `documentation_update_candidate_requirements`, `documentation_update_candidate_architecture`, `documentation_update_candidate_delivery`, `documentation_record_candidate_test_run`, `documentation_record_candidate_release` |
| 후보 파일 저장 | 1 | `documentation_write_candidate_file` |
| 기획안 대조 | 2 | `documentation_source_coverage`(조회), `documentation_record_source_coverage`(기록) |
| 검증·미리보기·반영 | 4 | `documentation_validate_package`, `documentation_preview_package`, `documentation_apply_package`, `documentation_package_status` |
| 구현 단계 | 4 | `implementation_next_task`, `implementation_task_context`, `implementation_record_evidence`, `implementation_link_root_agents` |

`documentation_preview_adaptive_wizard`는 읽기 전용(`readOnlyHint`)이며 Run을 만들지 않고 1·2차 질문과 답을 실제 시작·제출 규칙으로 검증한다. Codex는 질문 UI가 Plan 모드에만 있고 Plan 모드에서는 저장 호출을 하지 않으므로, Plan 모드에서 이 도구로 설문을 끝내고 계획 실행(기본 모드)에서 같은 값으로 시작·제출·후보 작성을 한다.
기존 spec_id Tool 10개는 직접 대체된 뒤 이번 breaking release에서 **제거 완료**됐다.
전체 inventory와 migration 근거는
[`progress/MCP_PUBLIC_TOOL_TRANSITION_AUDIT.md`](progress/MCP_PUBLIC_TOOL_TRANSITION_AUDIT.md)를 참고한다.

## Run 전용 후보 파일 저장

모델은 본문을 작성하고 서버는 후보 파일만 저장한다. 모델이 서버 출력 폴더를 셸로 직접 수정할
필요가 없다. 기존 직접 편집은 호환되지만 기본 작성 경로는 `documentation_write_candidate_file`이다.

```json
{
  "run_id": "run-example-0001",
  "expected_run_version": 7,
  "relative_path": "docs/REQUIREMENTS.md",
  "content": "# 요구사항\n\n모델이 작성한 전체 본문\n",
  "expected_file_sha256": null,
  "idempotency_key": "candidate-file-0001"
}
```

- 신규 파일은 `expected_file_sha256=null`로 부재를 요구한다. 기존 파일은 package status의
  `candidate_files`에서 해당 상대 경로의 `sha256`을 읽어 전달한다. 다음 파일은 직전 응답의
  `run_version`을 사용한다. 저장 단위는 파일 하나의 전체 본문이며 줄바꿈을 바꾸지 않는다.
- 허용 경로는 기존 문서·토큰·HTML·API 계약만이다. 임의 경로·원본 복사·삭제·셸 실행은 제공하지 않는다.
  UTF-8 파일당 최대 1,000,000바이트, package 최대 32개 파일 제한을 유지한다.
- `CREATED`·`UPDATED`·`UNCHANGED`·`REPLAYED`·`CONFLICT`를 구분한다. `stored_sha256`은 처리 기록의
  본문 해시, `current_file_sha256`은 현재 실제 파일 해시다. 과거 요청 재확인이 최신 내용을 덮어쓰지 않는다.
- 응답 유실·중단 뒤에는 **모든 원래 입력과 같은 `idempotency_key`**를 그대로 재전송한다. 완료 기록을
  오래된 Run version 검사보다 먼저 확인한다. 동일 key에 다른 본문·경로·조건을 전달하면 거부한다.
  충돌 시 현재 내용을 검토하고 새 key와 최신 version/hash로 요청한다.
- 변경 전 intent를 SQLite에 본문 없이 영속하고 검증·preview binding을 무효화한다. 파일을 같은
  디렉터리의 임시 파일로 준비해 원자 교체한 뒤 완료 기록을 저장한다. `pending_candidate_write`가 있으면
  원래 요청 복구 전 validate/preview/apply와 lifecycle 변경을 차단한다. 임시·잠금 파일은 패키지에서 제외한다.
- 같은 내용 저장은 기존 검증·preview binding을 유지한다. 새 재시도 기록 저장으로 Run version은 증가할 수
  있으므로 항상 반환된 값을 따른다. 실제 변경은 재검증이 필요하며 `.mvpmcp`를 직접 변경하지 않는다.
- MCP도 호스트 정책에 따라 승인이 필요할 수 있다. 이 기능은 Codex 승인 심사의 시간 초과를 없애는 보장이
  아니라 작업 공간 밖 셸 쓰기 의존을 제거하는 기능이다. 새 Tool이 없으면 서버 재연결·클라이언트 지침 갱신이 필요하다.

## 2단계 적응형 Wizard (현재 기본)

- canonical 시작 호출은 `write_policy`를 생략한다. 서버는 기본 `safe_auto_apply`를 Run에 고정하며,
  1차·2차 native 질문 schema에서 파일 반영 정책을 묻지 않는다. 사용자가 후보만 명시적으로 요청하면
  `write_policy=generate_only`를 전달할 수 있으며, 이후 정책은 Run 동안 바꿀 수 없다.
- 1차 질문 schema는 작업 유형, 만들 것, 쓰는 곳, 분야, 불편한 점, 바라는 변화, 성공 기준, 처음 쓸 사람,
  제약·위험, 기술 선호, 기존 프로젝트 위치를 묻고, 선택한 작업 유형에 맞는 세부 문항(새 프로젝트 2개, 그 외 3개)만
  표시한다. 첫 버전 기능 범위는 2차에서 묻는다.
- 2차 질문 schema는 최초 요청·1차 답변·저장소 근거를 바탕으로 모델이 만든 3~10개 질문만 표시한다. 1차
  문항을 반복하지 않는다. 제품이면 자주 하는 작업, 새 프로젝트·기능 추가면 첫 버전 필수 기능을 반드시 묻고, AI가 채운
  1차 답은 `confirm_*` 문항으로 확인받는다. 색·분위기·웹 반응형은 필수로 묻지 않는다.
- 선택형 schema의 `options`는 최대 20개다. `multiselect`에는 `max_selections`(최대 20)를 둘 수 있고,
  `allow_other=true`일 때 마지막 native **기타(직접 입력)** 값을 허용한다. 기타는
  `{"selected": ["기존 선택값"], "other_text": "자유 입력"}`로, 일반 선택은 기존 `str` 또는 `list[str]`로
  저장한다. 따라서 기존 Run의 답변 형식은 유지된다.
- 서버 선택형 문항은 선택지 2~4개다(`design_must_features`만 1~20개 예외, 클라이언트가 4개씩 나눠 묻는다).
  Claude Code `AskUserQuestion`에는 그대로 1:1로 넣는다. 한 문항에 3개까지만 보여 주는 호스트는 client Skill의
  `다음 선택지`·포함/제외 규칙을 쓴다. 이 변환은 호스트가 수행하며 서버는 별도 form을 만들지 않는다.
- Run은 SQLite에 `request_key`, 제출 snapshot hash, version, 불변 `write_policy`, `spec_id`, 서버 발급
  `candidate_root`, Run-scoped 요구사항·설계·전달·검증·릴리스 lifecycle, candidate 검증 revision,
  preview hash와 적용 이력을 저장한다. 동일 요청·같은 2차 질문의 재호출은 새 설문이나 새 초안을 만들지
  않는다.
- localhost HTTP form·`file://` URL·URL elicitation을 제품 경로로 사용하지 않는다. 서버는 질문 schema와
  Run·답변·후보 저장 기록을 영속하며, 실제 UI는 각 MCP 클라이언트 호스트가 지원할 때만 제공된다. 현재 Codex Desktop
  Default 모드의 native form 표시는 지원되지 않음이 실제 테스트로 확인됐다.
- 2차 제출 결과는 Run 전용 candidate root를 발급한다. 서버는 디자인 문서·토큰·HTML·REVIEW를
  만들지 않으며, 모델이 문서 본문을 작성해 후보 저장 Tool로 전달한다. MCP는 후보 저장과
  deterministic 검증·preview·충돌 보존·원자 반영을 맡는다.
- `documentation_preview_package`는 `safe_auto_apply`일 때 실제 반영까지 수행할 수 있으므로
  destructive Tool로 표시된다. 다른 정책에서는 대상 프로젝트를 바꾸지 않는다.

### Run-scoped candidate lifecycle

- 구조화 계약 변경 Tool은 `run_id`와 최신 `expected_run_version`을 받는다. 오래된 version은 거절하며,
  테스트·릴리스 기록은 `idempotency_key`로 같은 재시도를 안전하게 반환한다.
- 요구사항 변경은 설계·전달·검증·릴리스를, 설계 변경은 전달·검증·릴리스를, 전달 변경은 검증·릴리스를
  재검토 상태로 만든다. 이때 이전 TEST·릴리스 기록은 지우지 않고 당시 TEST 계약과 함께
  `documentation_package_status`의 `superseded_evidence`로 옮기며 현재 결과로 인정하지 않는다.
- TEST·RELEASED 기록은 append-only이며 RELEASED에는 현재 TEST 계약 전체의 PASS 증거가 필요하다.
- 구조화 변경은 기존 candidate validate/preview binding을 지우고 `candidate_sync_required`를 설정한다.
  모델은 `documentation_package_status`가 반환한 lifecycle을 candidate Markdown에 반영한 뒤 다시
  validate/preview해야 한다. 이 과정은 `.mvpmcp/`를 쓰지 않는다.

### 클라이언트 질문 대기와 자동 반영 권한

- 질문 대기는 지원되는 호스트 UI가 있을 때만 MCP Tool 호출 밖에서 수행된다. 서버가 브라우저 제출을 기다리며
  Tool timeout과 결합하지 않는다. 현재 Codex Desktop Default 모드는 그 UI를 제공하지 않으므로 이 경로를
  끝까지 진행할 수 없다. 앱·클라이언트 자체의 세션 만료·재개 보장은 각 클라이언트의 기능 범위이며,
  서버 모델 worker나 timeout 뒤 자동 재개 기능은 도입하지 않는다.
- 기본 Run의 candidate 작성·검증·preview 완료는 **문서 패키지 저장 완료 (.mvpmcp에 문서만 생성됨)**을 뜻한다.
  문서는 `<project_root>/.mvpmcp/<spec_id>/`에만 저장하고 대상 제품 코드 구현 권한을 주지 않는다. 완료 뒤
  제품 코드 구현 여부를 자동으로 묻지 않으며, **`MVP 제품 코드 구현 시작`**이라는 명시 요청 전에는 제품
  소스·테스트·빌드·배포를 시작하지 않는다.
- 명시적 `generate_only`의 candidate 작성·검증·preview 완료만 **문서 후보 저장 완료 (코드 구현 없음)**으로
  종료하며, 이 경우 `.mvpmcp/`를 변경하지 않는다.

## 후보·생성 구조

```text
<mvp_mcp_output_dir>/runs/<run_id>/candidate/   # 모델이 실제로 작성하는 후보
<mvp_mcp_output_dir>/previews/<run_id>/<id>/    # exporter가 보존하는 preview snapshot
<project_root>/.mvpmcp/<spec_id>/               # 기본 Run별 문서 패키지 반영
```

```text
<project_root>/.mvpmcp/
└── <spec_id>/
    ├── AGENTS.md
    ├── README.md
    ├── docs/
    │   ├── REQUIREMENTS.md
    │   ├── ARCHITECTURE.md
    │   ├── IMPLEMENTATION_PLAN.md
    │   ├── TEST_PLAN.md
    │   ├── RELEASE_RUNBOOK.md
    │   ├── SECURITY_PRIVACY.md     # 위험 신호가 있을 때
    │   ├── MIGRATION_PLAN.md       # 기존 데이터 변경 시
    │   └── SOURCE_COVERAGE.md      # 기획안을 등록했을 때(서버가 생성)
    ├── api/
    │   └── openapi.yaml            # HTTP API 제공·변경 시
    ├── prototype/                  # 이전 Run 호환용(새 Run은 만들지 않음)
    │   ├── index.html
    │   └── REVIEW.md
    └── .manifest.json              # 관리 파일 해시·design_hash·생성 근거
```

일반 adaptive Wizard는 핵심 6문서를 생성한다. `PROTOTYPE_4`와 네 가지 저위험
확인 진술을 충족한 1인·로컬 프로토타입만 세 실행 문서를 `DELIVERY_CHECKLIST.md`로 합쳐 핵심
4문서를 생성한다. 위험 또는 운영 조건이 생기거나 확인 진술이 빠지면 자동으로 6문서로 승격한다.
`SECURITY_PRIVACY.md`와 `MIGRATION_PLAN.md`는 조건부 문서이므로 일반 프로젝트는 6개, 위험과
데이터 변경이 모두 있는 프로젝트는 8개 Markdown 문서가 된다. 기획안을 등록한 Run은 서버가 만드는
`SOURCE_COVERAGE.md`가 여기에 1개 더해진다.
`openapi.yaml`과 HTML은 문서 수에 포함하지 않는 보조 산출물이다.

각 Markdown 문서는 가이드의 전체 목적·목차를 유지한다. 해당 없는 절은 삭제하지 않고
근거가 있는 `해당 없음` 또는 후속 계획을 남겨 구조 비교와 인수인계가 가능하게 한다.
`docs/ARCHITECTURE.md`는 기술 선택의 근거 상태를 포함한 `## 기술 스택` 표와
`[KEEP/NEW/MODIFY/REMOVE/OPTIONAL]` 라벨을 쓴 `## 디렉터리 구조`를 기술 SSOT로 둔다.
기술 스택 표의 머리글·구분선과 허용 근거 상태는 2차 제출의 `DRAFT_READY` 응답과 후보가 있는 Run의
`documentation_wizard_run_status` 응답에서 `technology_stack_table`로 제공한다.
머리글 검증 실패 시 오류에 교정용 Markdown을 반환한다.

## HTML 프로토타입 계약

- mvp-mcp는 디자인에 관여하지 않는다. 2차 설문에 색·분위기·웹 반응형 질문이 없고, DRAFT_READY에서 MVPDESIGN·
  디자인 토큰·서버 시제품·REVIEW를 만들지 않는다.
- 서버 흐름에 시제품 단계가 없다(`prototype_brief` 제거). 후보에 `prototype/index.html`을 만들지 않고, 반영 뒤
  사용자가 `/mvpmcp:mvpmcpprototype`로 반영된 문서를 방안 삼아 `outputs/`에 시제품을 만든다.
- 후보에 `prototype/index.html`이 들어오면(이전 Run 등) 허용 경로로 받아 아래 검사만 적용한다.
- 검사가 시제품에 요구하는 것은 HTML 문서 구조와 외부 http(s) 자원·`@import` 금지(스킬 작업 절차 4)뿐이다.
- 이전 Run에 서버가 만든 MVPDESIGN·토큰·REVIEW가 남아 있으면 기존 4파일 계약(design_hash 등) 검사를 그대로 받는다.
- 서버 시제품 렌더러·디자인 산출물 렌더러·palette 코드는 연결만 끊어 두었고, 실제 품질 확인 뒤 삭제 여부를 정한다.

## 안전한 적용

미리보기는 각 파일을 `CREATE`, `UPDATE`, `KEEP`, `CONFLICT`, `STALE`로 분류한다. 적용 시
미리보기 이후 대상 해시가 바뀌지 않았는지 다시 확인하고, 임시 경로에 쓴 뒤 교체한다. 실패하면
이미 변경한 파일을 복구한다. 복구하지 못한 파일이 있으면 나머지를 계속 복구하고 이전 본문을
`.mvpmcp/<spec_id>/.transactions/<id>/backup/`에 남긴다. 이전 manifest가 관리하던 오래된 파일은 자동 삭제하지 않고
`STALE`로 보고한다. candidate 본문·run version·preview manifest hash 중 하나라도 달라지면 다시
검증·미리보기를 해야 하며, unmanaged 사용자 파일은 어떤 정책에서도 덮어쓰지 않는다.

## 개발 검증

```powershell
uv run ruff check
uv run black --check src tests
uv run mypy src
uv run pytest -q
```

구조와 도구 목록은 테스트가 강제한다. 의존성 조립은 `src/mvp_mcp/main.py::build()`에만 두고,
도메인 계층에는 MCP·저장소 드라이버·렌더러 의존성을 넣지 않는다.

개인 Codex 플러그인은 `scripts/sync_codex_plugin.py`로 공용 Claude 플러그인의 두 스킬과 버전, 실행 파일 경로를
플러그인 원본에 동기화한 뒤 공식 cachebuster·validation·재설치 흐름을 사용한다.
설치 캐시는 직접 수정하지 않는다.
