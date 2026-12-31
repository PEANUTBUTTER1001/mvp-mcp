---
name: mvpmcp
description: Create a validated Human-AI repository documentation package from a product idea (Claude Code, Codex, Antigravity). Use only when the user explicitly types /mvpmcp, /mvpmcp:mvpmcp, or $mvpmcp.
disable-model-invocation: true
---

# mvp-mcp 문서 패키지 생성 — Claude Code·Codex·Antigravity 겸용

사용자가 `/mvpmcp`(Claude Code 플러그인은 `/mvpmcp:mvpmcp`, Codex·Antigravity는 `$mvpmcp`) 뒤에 제품·프로젝트
아이디어를 입력하면 Web Wizard·localhost URL을 열지 않는다. 기존 패키지는 `<project_root>/.mvpmcp/` 아래 Run
전용 폴더로 구분하고, 새 문서 생성은 아래 adaptive 경로를 사용한다.

사용자가 위 명령을 직접 입력했을 때만 시작한다. 명령 없는 문서 정리·기능 추가·버그 수정 같은 일반 요청에는 이 스킬과
시작·미리보기 도구를 쓰지 않는다. 이미 시작한 Run의 재개와 Codex 계획 실행은 같은 흐름의 계속이므로 다시 입력받지 않는다.

## 클라이언트별 질문 도구

| 클라이언트 | native 질문 도구 | 한 번에 | 선택지 표시 |
|---|---|---|---|
| Claude Code | `AskUserQuestion`(자동 “기타” 입력) | **최대 4문항** | 서버 선택지 2~4개를 그대로 1:1 |
| Codex | `request_user_input`(**Plan 모드에서만 제공**) | 1~3개씩 | 한 문항에 최대 3개, 넘으면 `다음 선택지`·포함/제외 |
| Antigravity | `ask_question`(multiple-choice·기타 자유 입력) | 1~3개씩 | 한 문항에 최대 3개, 넘으면 `다음 선택지`·포함/제외 |

1. **질문 도구 사전 확인:** 현재 도구 목록에서 위 표의 도구 하나를 찾는다. 없으면 Wizard Run을 만들지 말고
   중단하며, 채팅 메시지·브라우저·별도 form·제출 확인으로 우회하지 않는다. Codex에서는 사용자가 먼저
   `/plan` 또는 `Shift+Tab`으로 Plan 모드를 켜야 `request_user_input`이 생긴다. 스킬은 모드를 전환할 수 없다.
   Codex에서 도구가 없으면 “Plan 모드(`/plan` 또는 `Shift+Tab`)를 켠 뒤 같은 요청으로 다시 시작하세요”라고
   보고한다. 다른 클라이언트는 native 질문 UI가 필요하다고 보고한다. **Codex는 아래 2~6단계 대신
   「Codex: Plan 모드 설문 → 계획 실행 저장」 절을 따른다.**
1a. **기획안 원본 확정:** 「기획안 원본 확정과 대조」 절에 따라 원본 파일을 정하고 전문을 읽는다. 이미 있는 기획안은
   새로 만들지 않는다.
2. 절대 `project_root`와 작업별 8자 이상 불투명 `request_key`를 정해
   `documentation_start_adaptive_wizard(phase="intake")`를 `write_policy` 없이 호출한다. 기본
   `safe_auto_apply`는 질문 완료 뒤 검증된 문서를 `.mvpmcp/<spec_id>/`에 자동 반영한다. 사용자가
   명시적으로 후보만 요청한 경우에만 `write_policy="generate_only"`를 보낸다.
3. 반환된 질문은 현재 답으로 `visible_when`을 평가하고, 선행 답이 필요한 문항을 같은 묶음에 섞지 않은 채
   위 표의 한도로 표시한다. 질문 `id`별 답을 보존한다.
4. 표시 규칙:
   - **Claude Code(`AskUserQuestion`)**: 서버 선택형 문항의 선택지는 2~4개이므로 `option_labels` 표시명을
     **그대로 1:1**로 넣는다(묶기·페이지 넘김 없음). `multiselect`는 `multiSelect: true`로 묻는다.
     `design_must_features`(개수 제한 없음)만 선택지가 4개를 넘을 수 있으니 4개씩 나눈 복수 선택 문항으로 묻고
     고른 값을 원래 id 배열에 합친다. 남은 후보가 1개면 `포함` / `이번엔 안 함` 두 선택지로 묻는다.
   - **Codex·Antigravity(한 문항 3개 한도)**: `select`의 2~3개 option은 그대로 표시한다. 4개 이상이면 실제
     option 두 개와 `다음 선택지`를 반복 표시하고, `다음 선택지`는 답으로 저장하지 않는다. `multiselect`는
     option별 `포함` / `제외` 질문으로 바꿔 최대 3개 문항씩 묶고 `포함`만 원래 question id의 배열에 합친다.
   - 공통: `max_selections`·`exclusive_options`를 넘는 조합은 제출하지 않는다. `allow_other=true`이면 호스트의
     기타 자유 입력을 `{"selected": [...], "other_text": "..."}`로 저장한다. `allow_other=false` 문항에 기타
     입력이 오면 저장하지 말고 같은 문항을 한 번 더 묻는다.
   - `text`·`textarea`는 요청·저장소 근거 기반 추천 답 2개와 host-native 기타 자유 입력으로만 묻는다. UI가 자유
     입력을 제공하지 않으면 텍스트 채팅으로 바꾸지 말고 지원 불가를 보고하고 중단한다.
5. 한 phase의 표시 대상 답을 모두 모아 `documentation_submit_adaptive_wizard_answers(run_id, phase, answers)`를
   한 번 호출한다. 제출 후 즉시 다음 작업으로 이어가며 사용자의 별도 “제출” 메시지를 기다리지 않는다.
6. intake 답변과 실제 저장소 근거로 1차 항목을 반복하지 않는 3~10개 `design_questions`를 만들고 같은
   `run_id`로 `phase="design"`을 연다. 같은 묶음·선택·기타 규칙으로 질문 도구와 제출 Tool을 사용한다.
   2차에서는 `write_policy`·파일 반영 정책을 묻지 않는다.
6a. 제품 앱의 2차 질문에는 `required_design_question_ids`의 ID를 모두 포함한다: `design_frequent_user_tasks`(라벨: “사용자가 이 제품에서 자주 하는 작업은 무엇인가요?”), 새로 만들기·기능 추가는 `design_must_features`, AI 추정 항목은 `confirm_*`.
7. `DRAFT_READY` 뒤 별도 채팅 질문·생성 승인을 요구하지 말고 최신 `expected_run_version`으로
   `documentation_update_candidate_requirements` →
   `documentation_update_candidate_architecture` → `documentation_update_candidate_delivery`를 호출한다.
   `documentation_package_status`가 반환한 `candidate_lifecycle`을 **서버가 발급한 `candidate_root` 안에만**
   UTF-8 후보 문서로 반영하고, 원본 기획안이 있으면 같은 절의 대조를 끝낸다. `candidate_sync_required`가 해소되면 `documentation_validate_package` →
   `documentation_preview_package`를 실행한다. 기본 정책은 충돌이 없을 때 `.mvpmcp/<spec_id>/`에 문서만 자동
   반영하며 기존 `.mvpmcp` 루트와 다른 Run 폴더는 덮어쓰지 않는다.

## 기획안 원본 확정과 대조

질문 도구를 확인한 뒤 Wizard를 시작하기 전에 원본부터 정한다. 대화로 요청하든 파일로 요청하든 **원본 파일 하나**를
기준으로 문서를 만든다.

| 상황 | 처리 |
|---|---|
| 기획안 파일을 지정함 | 새로 만들거나 확인 질문을 하지 않고 그 파일을 원본으로 쓴다 |
| 기획안 전문을 메시지에 붙여 넣음 | 고치지 않고 그대로 저장해 원본으로 쓴다. 확인 질문은 하지 않는다 |
| 대화로만 기획함 | 아래 규칙으로 기획안을 작성·저장하고 1회 확인한 뒤 원본으로 쓴다 |
| 파일이 있고 이후 대화에서 결정이 바뀜 | 새로 만들지 않는다. 바뀐 내용만 1회 확인해 반영하고, 원본 파일은 동의할 때만 고친다 |
| 지정하지 않았는데 기획안 후보 파일이 있음 | 어느 파일을 쓸지 1회 묻는다. 임의로 고르지 않는다 |
| 한 줄 아이디어뿐이고 정한 내용이 거의 없음 | 기획안을 만들지 않고 `source_plan_origin="none"`으로 기존 설문을 진행한다 |

**대화로 기획안 작성**
- `<project_root>/docs/PRODUCT_PLAN.md`에 저장한다. 같은 이름이 있으면 덮어쓰지 않고 `PRODUCT_PLAN-2.md`처럼 번호를 붙인다.
- 요약하지 않는다. `확정`·`보류`·`제외`·`미정` 제목을 모두 두고(내용이 없으면 `없음`) 수치·화면 문구·예외·이유·출처까지
  적는다. 바뀐 결정은 최종안을 적고 이전 안은 변경 내역에 남긴다. 대화에 없는 내용을 확정 사항으로 보태지 않는다.
- 마지막에 `## 대화 확인 목록`을 두고 **사용자 발언을 처음부터 순서대로 한 행씩** `번호 | 사용자 발언 | 기획안 반영 위치`
  표로 적는다. 한 발언에 결정이 여러 개면 행을 나누고, 무관한 발언은 `기획 무관`으로 적는다. 사용자가 동의한 AI 제안도
  그 제안 내용과 함께 적는다. 이 목록을 채우며 기획안에 없는 결정을 찾아 본문에 보완한다.
- 앞선 대화가 요약됐으면 클라이언트가 제공하는 대화 기록 원문을 읽어 채운다. 원문을 확인할 수 없는 부분은 추정해 채우지
  말고 미정으로 표시해 확인 때 알린다.
- 비밀번호·API 키 같은 비밀값은 적지 않는다.
- 저장 경로, 확인한 발언 수, 원문을 못 본 구간, 확정·보류·제외·미정 요약을 보여 주고 native 질문 도구로 “빠지거나 잘못된
  결정이 있나요?”를 **1회만** 묻는다(`이대로 진행` / `고칠 내용 있음`, 기타 입력 허용). 고칠 내용은 Wizard를 시작하기 전에
  반영한다. 이 확인은 문서 생성 승인 요구 금지의 예외다.

**원본 사용**
- `phase="intake"` 시작 때 원본을 서버에 등록한다: 있던 파일·붙여 넣은 기획안은 `source_plan_origin="file"`, 대화로 작성한
  기획안은 `"conversation"`, 한 줄 아이디어만 `"none"`. `source_plan_path`에는 `project_root` 안의 `.md`·`.txt` 경로를 넣는다.
  밖에 있는 파일은 `docs/`에 그대로 복사하고, Word·PDF는 전문을 `.md`로 옮겨 등록한다(요약 금지, 원본 유지).
- 서버는 원본을 `SRC-001` 같은 항목으로 나눠 보관한다. 시작 뒤 원본을 고쳤으면 새 `request_key`로 다시 시작한다.
- 기억에 의존하지 말고 원본 파일을 디스크에서 **처음부터 끝까지 다시 읽는다.** 길면 나눠서 끝까지 읽는다. 읽지 못하면
  내용을 추정하지 말고 중단해 보고한다.
- `user_request`에는 요청 요지와 원본 파일 경로를 적는다(8,000자 한도, 전문을 넣지 않는다). 중단된 Run을 재개할 때도 이
  경로의 원본을 다시 읽는다.
- 원본은 최초 요청의 일부로 본다. 1·2차 문항 중 원본에 답이 명시된 것은 묻지 않고 그 답을 제출하며, 첫 질문 앞에 채운
  내용을 짧게 알린다. 원본에 없거나 미정인 것만 묻는다. 필수 2차 문항은 답이 원본에 있어도 `design_questions`에 포함한다.
- 요구사항·수용 기준에는 원본의 수치·문구·예외를 뭉뚱그리지 말고 그대로 옮긴다.

**대조 (`documentation_validate_package` 전에 완료)**
- 서버는 처리 기록이 없거나 근거가 맞지 않는 항목이 **하나라도 있으면 검증·반영을 거부한다.**
- 후보 문서를 모두 저장한 뒤 `documentation_source_coverage(run_id)`를 `next_offset`이 null이 될 때까지 읽고, 항목마다 실제
  문서를 확인해 `documentation_record_source_coverage(run_id, expected_run_version, entries)`로 기록한다.
  - `반영`: `locations=["docs/REQUIREMENTS.md#FR-001"]`처럼 실제 ID나 절 제목. 원문의 수치·따옴표 문구·URL·핵심어가 그 위치에
    있어야 한다.
  - `변경`: 이후 대화·설문에서 다르게 정한 항목. 위치와 사유를 적는다. 검사를 피하려고 쓰지 않는다.
  - `보류`·`제외`: 사유만 적는다. 사유가 같은 항목만 묶는다.
- 빠졌다고 나온 항목은 **먼저 후보 문서를 보완한다.** 기록을 맞추려고 `변경`·`제외`로 바꾸지 않는다.
- 색·레이아웃·토큰 같은 디자인 항목은 `제외`로 적고 사유에 “시제품 단계에서 원문 참조”를 남긴다. 원문은 서버가 만드는
  `docs/SOURCE_COVERAGE.md`에 그대로 보존된다. 이 파일은 직접 만들지 않는다.
- 원본·이후 대화·설문 답에 근거가 없는 `변경`·`보류`·`제외`(디자인 항목 제외)가 있으면 preview 전에 목록과 사유를 보여 주고
  native 질문으로 1회 확인한다. 근거가 있으면 묻지 않는다. 이 확인도 승인 요구 금지의 예외다.
- 문서를 고치면 서버가 다시 대조한다. `unresolved_count`가 0일 때만 `status → validate → preview`로 간다.
- 서버는 글자·수치가 남았는지만 검사하고 뜻이 같은지는 판단하지 못한다. 조건·예외가 뒤바뀌지 않았는지는 직접 확인한다.
- 완료 응답에 원본 경로(새로 저장했으면 그 사실)와 `반영`·`변경`·`보류`·`제외` 개수, 변경·제외한 내용을 알린다.

## Codex: Plan 모드 설문 → 계획 실행 저장

Codex는 질문 UI(`request_user_input`)가 Plan 모드에만 있고, Plan 모드에서는 저장 호출(시작·제출·후보 작성)을
하지 않는다. 그래서 설문과 저장을 두 단계로 나눈다.

1. **Plan 모드(저장 없음)**: 저장 도구를 호출하지 않고 읽기 전용 `documentation_preview_adaptive_wizard`만 쓴다.
   - 먼저 「기획안 원본 확정과 대조」 절로 원본을 정한다. 이미 있는 파일은 경로만 적는다. 새로 작성하거나 고친 기획안은
     Plan 모드에서 저장하지 않고 확인을 마친 **전문**을 계획의 `기획안 원문` 절에 저장 경로와 함께 넣는다(요약 금지).
   - `documentation_preview_adaptive_wizard(suggested_answers)` → 1차 질문·`prefilled_summary`를 받아 위 표시 규칙으로 묻는다.
   - `documentation_preview_adaptive_wizard(suggested_answers, intake_answers)` → 1차 답 검증,
     `required_design_question_ids`·`design_question_guidance`를 받는다. 오류면 해당 문항을 다시 묻는다.
   - 1차 답과 저장소 근거로 3~10개 2차 질문을 만들어 `design_questions`로 검증한 뒤 묻고, `design_answers`까지
     함께 보내 검증한다. 오류면 질문이나 답을 고쳐 다시 검증한다.
   - 계획 본문에 확정값을 **JSON 블록 하나**로 적는다: `user_request`, 절대 `project_root`, 새 `request_key`,
     `source_plan_origin`, `source_plan_path`, `suggested_answers`, `intake_answers`, 검증된 `design_questions`, `design_answers`. 계획 실행 시
     mvp-mcp 문서 패키지만 저장되고 제품 코드는 만들지 않는다고 함께 적는다.
2. **계획 실행(기본 모드, 질문 없음)**: 계획에 `기획안 원문`이 있으면 먼저 그 경로에 그대로 저장하고 다시 읽는다. 이어서 계획의 JSON 값을 그대로 써서
   `documentation_start_adaptive_wizard(phase="intake", source_plan_origin, source_plan_path, suggested_answers)` →
   `documentation_submit_adaptive_wizard_answers(phase="intake", intake_answers)` →
   `documentation_start_adaptive_wizard(phase="design", run_id, design_questions)` →
   `documentation_submit_adaptive_wizard_answers(phase="design", design_answers)` → 아래 7단계(후보 작성·검증·반영)를
   진행한다. 저장 호출이 검증 오류를 내면 새 질문을 하지 말고 중단해 고칠 문항과 오류를 보고한다(기본 모드에는
   질문 UI가 없다). 기획안의 필수 제목·표 형식 오류만은 결정 내용을 바꾸지 않고 고쳐 다시 시작한다. 사용자가 Plan 모드로 돌아가 해당 답만 고치면 된다.
3. `PLEASE IMPLEMENT THIS PLAN`(계획 실행)은 **Plan에서 확정한 답으로 문서 패키지를 저장하라는 승인으로만**
   해석한다. 제품 코드 구현 승인은 아니다.

후보의 `docs/ARCHITECTURE.md` → `## 기술 스택`에는 2차 제출 응답의 `technology_stack_table`을 사용한다.
기존 Run에서는 `documentation_wizard_run_status(run_id)`의 같은 필드를 읽는다. `markdown_header`의 두 줄을
그대로 넣고, `allowed_evidence_statuses`를 사용해 빈 칸 없는 기술 행을 최소 한 개 작성한다.
헤더 검증 오류가 나면 `issues`에 표시된 두 줄로 교체하고 기존 기술 행의 정보와 근거를 보존한다.
같은 Run에서 해당 파일만 저장한 뒤 `documentation_package_status`의 최신 `run_version`과
`current_candidate_revision`으로 재검증한다. 성공하면 검증 응답의 `run_version`과 `candidate_revision`으로
preview를 호출한다. 이전 서버의 응답에 필드가 없어도 기존 흐름을 사용한다. 형식 오류에 교정 안내도 없으면
서버 갱신과 재연결을 안내한다.

후보 파일은 `documentation_write_candidate_file`에 `run_id`, `expected_run_version`, `relative_path`,
`content`(전체 본문), `expected_file_sha256`, `idempotency_key`를 전달해 한 파일씩 저장한다.
신규 파일의 hash는 `null`, 수정은 `documentation_package_status`의 `candidate_files[].sha256` 사용.
다음 호출에는 직전 응답의 `run_version` 사용. 후보 폴더에 쓰기 위한 셸 권한 상승은 사용하지 않는다.
응답 유실·`pending_candidate_write` 복구는 **원래 모든 입력과 같은 key**로 재시도한다. `CONFLICT`는
현재 내용·해시를 확인하고 새 key로 해결한다. `REPLAYED`의 저장 해시와 현재 파일 해시는 다를 수 있다.
저장 성공은 전체 검증 완료가 아니며 `status → validate → preview`를 유지한다. 새 Tool이 없으면
서버 재연결·지침 갱신 필요성을 보고한다. 기존 직접 편집은 호환 경로이며 기본 생성 흐름에서는 사용하지 않는다.

## 기본 문서 저장 종료 규칙

- 기본 Run의 candidate 작성·검증·preview가 끝나면 완료 응답은 **`문서 패키지 저장 완료 (.mvpmcp에 문서만 생성됨)`**으로
  시작하고 `.mvpmcp/<spec_id>/`·candidate·preview 경로를 제공한다. 제품 코드는 만들지 않는다.
- 제품 코드 구현 여부를 자동으로 묻지 않는다. Codex Plan 모드의 `PLEASE IMPLEMENT THIS PLAN`도 제품 코드 구현
  승인으로 해석하지 않는다(문서 패키지 저장 승인일 뿐). **`MVP 제품 코드 구현 시작`**만 별도 제품 구현 승인이며, `계획 구현`·`구현할까요` 같은 모호한
  문구로 대상 제품을 구현·테스트·배포하지 않는다.
- 명시적 `generate_only` Run만 **`문서 후보 저장 완료 (코드 구현 없음)`**으로 끝내고 candidate·preview만 제공한다.

MCP 서버는 질문 schema와 영속 Run만 소유한다. 질문 UI는 클라이언트가 소유하며,
`documentation_wizard_run_status(run_id)`는 중단된 Run의 읽기 전용 복구 수단이다. 재개 때는 새 Run이나
`request_key`를 만들지 않고 열린 phase(`INTAKE_OPEN`이면 `intake_questions`, `DESIGN_OPEN`이면
`design_questions`)의 질문만 같은 규칙으로 다시 표시한 뒤 같은 `run_id`·phase로 제출한다.
기존 spec_id Tool 10개(`documentation_start`·`answer_question`·기존 validate/preview/apply·requirements·
architecture·delivery·test run·release)은 이번 breaking release에서 **제거 완료**됐다.
새 기본 경로는 Run-scoped candidate lifecycle이다.
실제 TEST/RELEASE 기록은 Run-scoped candidate Tool과 `idempotency_key`를 사용한다.

후보에는 실제 근거가 있는 `FR/AC → TASK → TEST → REL` 추적성을 기록하고, 실행하지 않은 테스트는
`NOT RUN`으로 남긴다. 저장소 근거가 없는 기술·버전을 확정 사실처럼 쓰지 않고 `RECOMMENDED`·`UNRESOLVED`로
표시한다. Markdown 문서가 SSOT다. 별도 요청 없이 대상 제품을 구현·테스트·배포하지 않는다.

## 시제품 (문서 반영 후 별도 스킬)

mvp-mcp는 디자인(색·분위기·레이아웃·화면 구성·토큰·MVPDESIGN)과 시제품에 관여하지 않는다. 후보에 `prototype/index.html`을 만들지 않고 문서만 작성·검증·반영한다. 반영(또는 preview)을 마치면 "시제품은 `mvpmcpprototype` 스킬(Claude Code는 `/mvpmcp:mvpmcpprototype`, Codex·Antigravity는 `$mvpmcpprototype`)로 방금 만든 `docs/*.md`를 방안 삼아 만들 수 있다"고 안내만 하고 직접 만들지 않는다. 사용자가 그 스킬을 명시적으로 실행할 때만 시제품을 만든다. 이전 Run에 남은 시제품·MVPDESIGN·토큰은 그대로 둔다.

## 쉬운 설문·구현 단계 (서비스 흐름 v2)

- 선택지는 `option_labels`의 표시명으로 보여 주고 값(option)으로 제출한다. `new_project` 같은 코드값을 사람에게 보이지 않는다.
- `exclusive_options`(예: `ai_suggest` “모르겠어요”)는 다른 보기와 함께 고르지 않는다. `default`는 미리 골라 둔 값이며 그대로 제출되면 AI 추정으로 기록된다.
- `required_unless`가 있는 문항은 나열된 문항 중 하나에 답이 있으면 비워도 된다(예: `pain_points` 또는 `pain_detail`).
- 시작할 때 최초 요청에 **명시된 사실만** `suggested_answers`로 넘긴다(`work_type`·`solution_family`·`primary_surface`·`app_domain_hint`·`initial_audience`). 선택지에 없는 말은 직접 입력으로 넣는다. 예: “안드로이드 날씨앱 만들거야” → `{"work_type": "new_project", "solution_family": ["product_application"], "primary_surface": ["android_app"], "app_domain_hint": {"selected": [], "other_text": "날씨"}}`. 요청에 없는 내용(불편한 점·대상 사용자 등)은 추정해 넣지 않는다.
- `from_request=true` 문항은 요청에서 확정됐으므로 질문 화면에 띄우지 않는다(답을 빼고 제출하면 서버가 채우고 AI 추정으로 기록). 첫 질문 묶음 앞에 시작 응답의 `prefilled_summary`를 한 줄로 보여 주고, 사용자가 고치면 그 문항 값을 직접 제출한다. 만들 것·종류처럼 질문 구성이 바뀌는 값을 고치면 새 `request_key`로 다시 시작한다.
- 1차 제출 결과의 `design_question_guidance`·`required_design_question_ids`를 기준으로 2차 질문을 만든다. `design_must_features`는 분석한 기능 후보로(개수 제한 없음), `confirm_*`는 AI 제안 문장으로 바꾼다. `scope_advice`가 있으면 문서에서 ‘첫 버전 / 다음 버전’ 분리안을 추론으로 표시한다.
- 서버 선택형 문항은 선택지 2~4개(`design_must_features`만 예외)다. “기타”에 적은 PC 프로그램·메신저·분야(예: 헬스) 같은 말은 서버가 분류로 해석하므로 코드값으로 바꿔 제출하지 않는다. `work_type=maintenance`(구조·문서 정리)는 후속 `maintenance_kind`를 함께 묻는다.
- 반영(APPLIED) 뒤 사용자가 구현을 요청하면 `implementation_next_task` → `implementation_task_context`로 작업 단위 명세만 읽고, 실제 실행한 TEST만 `implementation_record_evidence`로 기록한다. 루트 AGENTS.md 연결은 `implementation_link_root_agents(mode="preview")` 결과를 보여 주고 사용자가 동의할 때만 `mode="apply"`로 반영한다.
