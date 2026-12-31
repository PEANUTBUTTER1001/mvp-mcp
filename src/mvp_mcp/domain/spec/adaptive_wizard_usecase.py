"""client-native 2단계 Adaptive Wizard의 상태 전이 UseCase."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from secrets import token_urlsafe

from mvp_mcp.core.exceptions import PipelineError
from mvp_mcp.core.security import is_absolute_path

from .adaptive_wizard_model import (
    AdaptiveRunStatus,
    AdaptiveWizardQuestion,
    AdaptiveWizardRun,
    AdaptiveWizardSelectionAnswer,
    AdaptiveWizardSubmission,
    WritePolicy,
    make_submission,
)
from .adaptive_wizard_policy import (
    intake_questions,
    product_design_question_guidance,
    required_product_design_question_ids,
    validate_design_color_answer,
    validate_design_questions,
)
from .adaptive_wizard_repository import AdaptiveWizardRunRepository
from .design_direction import build_product_design_contract
from .documentation_model import ChangeType, DocumentationIntake
from .intake_view import MOBILE_SURFACES, IntakeView, build_intake_view
from .model import ProjectType, RecommendedDecision, SpecDraft
from .ports import (
    CandidatePackageWorkspace,
    Clock,
    DesignArtifactRenderer,
    SourcePlanReader,
)
from .repository import SpecRepository, TemplateRepository
from .source_plan_model import SourcePlan, SourcePlanOrigin
from .source_plan_policy import build_source_plan, references_source_plan
from .usecase import ScopeMvpUseCase


class StartAdaptiveWizardUseCase:
    """1차 질문 schema를 가진 영속 Run을 시작하거나 같은 Run을 반환한다."""

    def __init__(
        self,
        runs: AdaptiveWizardRunRepository,
        clock: Clock,
        source_plans: SourcePlanReader,
    ) -> None:
        self._runs = runs
        self._clock = clock
        self._source_plans = source_plans

    def __call__(
        self,
        user_request: str,
        project_root: str,
        request_key: str,
        write_policy: WritePolicy | None = None,
        suggested_answers: Mapping[str, object] | None = None,
        source_plan_origin: SourcePlanOrigin = SourcePlanOrigin.NONE,
        source_plan_path: str = "",
    ) -> AdaptiveWizardRun:
        _validate_project_root(project_root)
        if not self._source_plans.project_exists(project_root):
            raise PipelineError(
                "adaptive_wizard",
                f"프로젝트 폴더가 없습니다: {project_root}",
                "경로를 확인하거나 폴더를 먼저 만든 뒤 같은 요청으로 다시 시작하세요.",
            )
        source_plan = self._load_source_plan(
            user_request, project_root, source_plan_origin, source_plan_path
        )
        effective_write_policy = write_policy or WritePolicy.SAFE_AUTO_APPLY
        now = self._clock.now()
        initial = AdaptiveWizardRun(
            id=f"run-{token_urlsafe(18)}",
            request_key=request_key,
            user_request=user_request.strip(),
            project_root=project_root,
            requested_write_policy=effective_write_policy,
            intake_questions=intake_questions(suggested_answers),
            source_plan=source_plan,
            created_at=now,
            updated_at=now,
        )
        run, _created = self._runs.create_or_get(initial)
        _assert_same_start_request(run, initial)
        return run

    def _load_source_plan(
        self, user_request: str, project_root: str, origin: SourcePlanOrigin, path: str
    ) -> SourcePlan | None:
        if origin is SourcePlanOrigin.NONE:
            if path.strip() or references_source_plan(user_request):
                raise PipelineError(
                    "source_plan",
                    "요청이 기획안·앞선 대화를 가리키거나 길어서 원본 등록이 필요합니다.",
                    "기획안 파일이 있으면 source_plan_origin='file', 대화·긴 요청문이면 전문을 "
                    "docs/PRODUCT_PLAN.md에 저장하고 'conversation' 또는 'file'로 "
                    "source_plan_path와 함께 다시 시작하세요.",
                )
            return None
        if not path.strip():
            raise PipelineError(
                "source_plan",
                "기획안 원본 경로가 비어 있습니다.",
                "project_root 안의 기획안 경로를 source_plan_path에 넣으세요.",
            )
        try:
            relative, content = self._source_plans.read(project_root, path.strip())
            return build_source_plan(origin, relative, content)
        except ValueError as exc:
            raise PipelineError(
                "source_plan",
                str(exc),
                "기획안을 고친 뒤 같은 요청으로 다시 시작하세요. 내용을 추정해 채우지 마세요.",
            ) from exc


class OpenAdaptiveDesignWizardUseCase:
    """모델이 만든 3~10개 맞춤 질문 schema를 Run에 한 번만 연다."""

    def __init__(
        self,
        runs: AdaptiveWizardRunRepository,
        clock: Clock,
    ) -> None:
        self._runs = runs
        self._clock = clock

    def __call__(self, run_id: str, questions: list[AdaptiveWizardQuestion]) -> AdaptiveWizardRun:
        run = _require_run(self._runs, run_id)
        submission = run.intake_submission
        intake_answers: dict[str, object] = dict(submission.answers) if submission else {}
        questions = _validated_design_questions(
            questions,
            {question.id for question in run.intake_questions},
            required_product_design_question_ids(
                intake_answers, submission.ai_inferred if submission else None
            ),
        )
        if run.status in {
            AdaptiveRunStatus.DESIGN_SUBMITTED,
            AdaptiveRunStatus.DRAFT_READY,
            AdaptiveRunStatus.CANDIDATE_VALIDATED,
            AdaptiveRunStatus.PREVIEW_READY,
            AdaptiveRunStatus.CONFLICTED,
            AdaptiveRunStatus.APPLIED,
        }:
            _assert_same_questions(run.design_questions, questions)
            return run
        if run.status is AdaptiveRunStatus.INTAKE_SUBMITTED:
            opened = run.model_copy(
                update={
                    "status": AdaptiveRunStatus.DESIGN_OPEN,
                    "design_questions": questions,
                    "version": run.version + 1,
                    "updated_at": self._clock.now(),
                }
            )
            run = self._runs.save(opened, expected_version=run.version)
        elif run.status is AdaptiveRunStatus.DESIGN_OPEN:
            _assert_same_questions(run.design_questions, questions)
        else:
            raise PipelineError(
                "adaptive_wizard",
                f"2차 Wizard를 열 수 없는 상태입니다: {run.status.value}",
                "1차 Wizard 제출이 완료된 같은 run_id를 사용하세요.",
            )

        return run


ANSWER_FORMAT_HINT = (
    "select는 option 값 문자열, multiselect는 option 값 배열, 선택지에 없는 직접 입력은 "
    '{"selected": [option 값...], "other_text": "직접 입력"}, text·textarea는 문자열로 보내세요. '
    "Run은 바뀌지 않았으니 같은 run_id·phase로 다시 제출하세요."
)


def _make_submission(
    questions: list[AdaptiveWizardQuestion], answers: dict[str, object], clock: Clock
) -> AdaptiveWizardSubmission:
    """답변 검증 실패를 내부 오류가 아닌, 클라이언트가 고쳐 다시 보낼 수 있는 안내로 바꾼다."""

    try:
        return make_submission(f"sub-{token_urlsafe(18)}", questions, answers, clock.now())
    except ValueError as exc:
        raise PipelineError(
            "adaptive_wizard", f"답변 형식이 질문과 맞지 않습니다: {exc}", ANSWER_FORMAT_HINT
        ) from exc


class SubmitAdaptiveWizardAnswersUseCase:
    """클라이언트 native 질문 UI가 모은 한 단계 답변을 원자적으로 저장한다."""

    def __init__(self, runs: AdaptiveWizardRunRepository, clock: Clock) -> None:
        self._runs = runs
        self._clock = clock

    def __call__(
        self, run_id: str, phase: str, answers: dict[str, object], revise: bool = False
    ) -> AdaptiveWizardRun:
        run = _require_run(self._runs, run_id)
        if phase == "intake":
            submission = _make_submission(run.intake_questions, answers, self._clock)
            if revise:
                return _revise_intake_submission(self._runs, run, submission, self._clock)
            return _record_intake_submission(self._runs, run, submission, self._clock)
        if phase == "design":
            submission = _make_submission(run.design_questions, answers, self._clock)
            _check_design_color(submission)
            return _record_design_submission(self._runs, run, submission, self._clock)
        raise PipelineError(
            "adaptive_wizard",
            f"알 수 없는 Wizard 단계입니다: {phase}",
            "phase에는 intake 또는 design만 사용하세요.",
        )


@dataclass(frozen=True)
class AdaptiveWizardPreview:
    """저장 없이 계산한 1·2차 질문·검증 결과(실제 시작·제출과 같은 규칙)."""

    intake_questions: list[AdaptiveWizardQuestion]
    intake_submission: AdaptiveWizardSubmission | None = None
    required_design_question_ids: list[str] = field(default_factory=list)
    design_question_guidance: list[AdaptiveWizardQuestion] = field(default_factory=list)
    design_questions: list[AdaptiveWizardQuestion] | None = None
    design_submission: AdaptiveWizardSubmission | None = None


class PreviewAdaptiveWizardUseCase:
    """Run을 만들거나 저장하지 않고 1·2차 질문과 답을 실제 시작·제출 규칙으로 검증한다.

    Codex는 질문 UI가 Plan 모드에만 있고 Plan 모드에서는 저장 호출을 하지 않으므로, Plan 모드에서
    이 미리보기로 설문을 끝내고 계획 실행 단계에서 같은 값으로 시작·제출한다.
    """

    def __init__(self, clock: Clock) -> None:
        self._clock = clock

    def __call__(
        self,
        suggested_answers: Mapping[str, object] | None = None,
        intake_answers: dict[str, object] | None = None,
        design_questions: list[AdaptiveWizardQuestion] | None = None,
        design_answers: dict[str, object] | None = None,
        write_policy: WritePolicy | None = None,
    ) -> AdaptiveWizardPreview:
        if design_answers is not None and design_questions is None:
            raise PipelineError(
                "adaptive_wizard",
                "2차 답은 2차 질문과 함께 검증해야 합니다.",
                "design_questions와 design_answers를 함께 보내세요.",
            )
        if design_questions is not None and intake_answers is None:
            raise PipelineError(
                "adaptive_wizard",
                "2차 질문은 1차 답을 기준으로 검증합니다.",
                "intake_answers를 함께 보내세요.",
            )
        questions = intake_questions(suggested_answers)
        if intake_answers is None:
            return AdaptiveWizardPreview(intake_questions=questions)

        intake = _make_submission(questions, intake_answers, self._clock)
        effective_policy = write_policy or WritePolicy.SAFE_AUTO_APPLY
        submitted_policy = intake.answers.get("write_policy")
        if submitted_policy is not None and submitted_policy != effective_policy.value:
            raise PipelineError(
                "adaptive_wizard",
                "최초 요청의 파일 반영 정책과 다른 제출값은 사용할 수 없습니다.",
                "새 write_policy가 필요하면 새 request_key로 Wizard를 시작하세요.",
            )
        answers: dict[str, object] = dict(intake.answers)
        required = required_product_design_question_ids(answers, intake.ai_inferred)
        preview = AdaptiveWizardPreview(
            intake_questions=questions,
            intake_submission=intake,
            required_design_question_ids=sorted(required),
            design_question_guidance=product_design_question_guidance(answers, intake.ai_inferred),
        )
        if design_questions is None:
            return preview

        validated = _validated_design_questions(
            design_questions, {question.id for question in questions}, required
        )
        design = None
        if design_answers is not None:
            design = _make_submission(validated, design_answers, self._clock)
            _check_design_color(design)
        return replace(preview, design_questions=validated, design_submission=design)


def _validated_design_questions(
    questions: list[AdaptiveWizardQuestion], intake_ids: set[str], required: set[str]
) -> list[AdaptiveWizardQuestion]:
    try:
        return validate_design_questions(questions, intake_ids, required)
    except ValueError as exc:
        raise PipelineError(
            "adaptive_wizard",
            f"2차 질문이 서버 계약과 맞지 않습니다: {exc}",
            "documentation_submit_adaptive_wizard_answers의 design_question_guidance를 "
            "기준으로 필수 문항을 포함해 다시 여세요.",
        ) from exc


def _check_design_color(submission: AdaptiveWizardSubmission) -> None:
    if "design_color_choice" not in submission.answers:
        return
    try:
        validate_design_color_answer(submission.answers["design_color_choice"])
    except ValueError as exc:
        raise PipelineError(
            "adaptive_wizard", str(exc), "메인 색상을 #RRGGBB로 다시 입력하세요."
        ) from exc


class GetAdaptiveWizardRunUseCase:
    """새 Wizard를 만들지 않고 영속 Run snapshot만 조회한다."""

    def __init__(self, runs: AdaptiveWizardRunRepository) -> None:
        self._runs = runs

    def __call__(self, run_id: str) -> AdaptiveWizardRun:
        return _require_run(self._runs, run_id)


class CreateAdaptiveWizardDraftUseCase:
    """2차 제출 snapshot을 기존 검증·preview 흐름의 scoped draft로 연결한다.

    이 호환 계층은 새 설문 답변을 다시 사용자에게 묻지 않는다. 이후의 요구사항·설계·TASK/TEST
    등록과 기존 preview는 그대로 재사용하므로, 후보 생성 전에도 현재 서버의 안전한 문서 계약을
    유지할 수 있다.
    """

    def __init__(
        self,
        runs: AdaptiveWizardRunRepository,
        specs: SpecRepository,
        templates: TemplateRepository,
        scope: ScopeMvpUseCase,
        candidates: CandidatePackageWorkspace,
        clock: Clock,
        design_artifacts: DesignArtifactRenderer | None = None,
    ) -> None:
        self._runs = runs
        self._specs = specs
        self._templates = templates
        self._scope = scope
        self._candidates = candidates
        self._clock = clock
        self._design_artifacts = design_artifacts

    def __call__(self, run_id: str) -> AdaptiveWizardRun:
        run = _require_run(self._runs, run_id)
        if run.status in _PACKAGE_READY_STATUSES:
            run = self._ensure_candidate_workspace(run)
            spec_id = run.spec_id
            assert spec_id is not None
            if self._specs.find_by_id(spec_id) is None:
                self._persist_scoped_draft(run, spec_id)
            return run
        if run.status is not AdaptiveRunStatus.DESIGN_SUBMITTED:
            raise PipelineError(
                "adaptive_wizard",
                f"2차 Wizard를 완료하지 않은 상태입니다: {run.status.value}",
                "2차 설문 제출을 완료한 run_id를 사용하세요.",
            )
        if run.intake_submission is None or run.design_submission is None:
            raise PipelineError(
                "adaptive_wizard",
                "제출 snapshot을 찾을 수 없습니다.",
                "documentation_wizard_run_status로 run 상태를 확인하세요.",
            )

        spec_id = f"adaptive-{run.id}"
        scoped = self._persist_scoped_draft(run, spec_id)
        candidate_root = self._candidates.ensure_workspace(run.id)
        if self._design_artifacts is not None:
            self._candidates.write_generated(
                run.id, candidate_root, self._design_artifacts.render(scoped)
            )
        ready = run.model_copy(
            update={
                "status": AdaptiveRunStatus.DRAFT_READY,
                "spec_id": scoped.id,
                "candidate_root": candidate_root,
                "version": run.version + 1,
                "updated_at": self._clock.now(),
            }
        )
        return self._runs.save(ready, expected_version=run.version)

    def _ensure_candidate_workspace(self, run: AdaptiveWizardRun) -> AdaptiveWizardRun:
        candidate_root = self._candidates.ensure_workspace(run.id)
        if run.candidate_root is not None:
            if run.candidate_root != candidate_root:
                raise PipelineError(
                    "candidate_package",
                    "Run의 candidate root가 서버가 발급한 경로와 다릅니다.",
                    "candidate_root를 변경하지 말고 새 Wizard run으로 다시 시작하세요.",
                )
            return run
        repaired = run.model_copy(
            update={
                "candidate_root": candidate_root,
                "version": run.version + 1,
                "updated_at": self._clock.now(),
            }
        )
        return self._runs.save(repaired, expected_version=run.version)

    def _persist_scoped_draft(self, run: AdaptiveWizardRun, spec_id: str) -> SpecDraft:
        assert run.intake_submission is not None
        assert run.design_submission is not None
        raw_intake = run.intake_submission.answers
        raw_design = run.design_submission.answers
        intake = _string_answers(raw_intake)
        design = _string_answers(raw_design)
        option_labels = {
            question.id: question.option_labels
            for question in [*run.intake_questions, *run.design_questions]
        }
        view = build_intake_view(
            raw_intake, raw_design, run.intake_submission.ai_inferred, option_labels
        )
        project_type = _resolve_project_type(view, intake)
        template = self._templates.get(project_type)
        if template is None:
            raise PipelineError(
                "adaptive_wizard",
                f"지원하지 않는 산출물 유형입니다: {project_type.value}",
                "project_type을 etc로 선택하거나 지원 유형을 사용하세요.",
            )
        draft = SpecDraft(
            id=spec_id,
            project_type=project_type,
            user_request=run.user_request,
            project_root=run.project_root,
            answers=_seed_template_answers(template.required_fields, view),
            intake={**intake, **{f"design_{key}": value for key, value in design.items()}},
            tech_stack=_resolve_tech_stack(template.default_stack, view),
            recommended_decisions=_recommended_stack_decision(view),
            design_contract=build_product_design_contract(raw_intake, raw_design, option_labels),
            documentation=_documentation_intake_for_adaptive_run(view),
            created_at=self._clock.now(),
        )
        self._specs.save(draft)
        return self._scope(spec_id, list(view.scope_features))


def _documentation_intake_for_adaptive_run(view: IntakeView) -> DocumentationIntake:
    from .documentation_model import PrototypePreview, UiSurface

    change_type = ChangeType.NEW if view.work_type == "new_project" else ChangeType.EXISTING
    if not view.is_product:
        return DocumentationIntake(change_type=change_type)
    surfaces = set(view.surfaces)
    ui_surfaces = []
    if view.has_web or surfaces - MOBILE_SURFACES:
        ui_surfaces.append(UiSurface.WEB)
    if surfaces & MOBILE_SURFACES:
        ui_surfaces.append(UiSurface.MOBILE)
    return DocumentationIntake(
        change_type=change_type,
        ui_surfaces=ui_surfaces or [UiSurface.WEB],
        prototype_preview=PrototypePreview.REQUIRED,
    )


def _record_intake_submission(
    runs: AdaptiveWizardRunRepository,
    run: AdaptiveWizardRun,
    submission: AdaptiveWizardSubmission,
    clock: Clock,
) -> AdaptiveWizardRun:
    if run.intake_submission is not None:
        _assert_same_submission(run.intake_submission, submission)
        return run
    if run.status is not AdaptiveRunStatus.INTAKE_OPEN:
        raise PipelineError(
            "adaptive_wizard",
            f"1차 제출을 기록할 수 없는 상태입니다: {run.status.value}",
            "run 상태를 조회한 뒤 재시도하세요.",
        )
    write_policy = run.requested_write_policy
    if write_policy is None:
        try:
            write_policy = WritePolicy(str(submission.answers["write_policy"]))
        except (KeyError, ValueError) as exc:
            raise PipelineError(
                "adaptive_wizard",
                "1차 Wizard의 파일 반영 정책이 올바르지 않습니다.",
                "write_policy를 선택한 뒤 설문을 다시 제출하세요.",
            ) from exc
    elif (
        submitted_policy := submission.answers.get("write_policy")
    ) is not None and submitted_policy != write_policy.value:
        raise PipelineError(
            "adaptive_wizard",
            "최초 요청의 파일 반영 정책과 다른 제출값은 사용할 수 없습니다.",
            "새 write_policy가 필요하면 새 request_key로 Wizard를 시작하세요.",
        )
    submitted = run.model_copy(
        update={
            "status": AdaptiveRunStatus.INTAKE_SUBMITTED,
            "write_policy": write_policy,
            "intake_submission": submission,
            "version": run.version + 1,
            "updated_at": clock.now(),
        }
    )
    return runs.save(submitted, expected_version=run.version)


def _revise_intake_submission(
    runs: AdaptiveWizardRunRepository,
    run: AdaptiveWizardRun,
    submission: AdaptiveWizardSubmission,
    clock: Clock,
) -> AdaptiveWizardRun:
    """2차 질문이 열리기 전까지만 1차 답변을 고칠 수 있다."""

    if run.status is AdaptiveRunStatus.INTAKE_OPEN:
        return _record_intake_submission(runs, run, submission, clock)
    if run.status is not AdaptiveRunStatus.INTAKE_SUBMITTED:
        raise PipelineError(
            "adaptive_wizard",
            f"2차 질문이 이미 열려 1차 답변을 고칠 수 없습니다: {run.status.value}",
            "다른 답으로 다시 시작하려면 새 request_key로 Wizard를 시작하세요.",
        )
    assert run.intake_submission is not None
    if run.intake_submission.payload_sha256 == submission.payload_sha256:
        return run
    revised = run.model_copy(
        update={
            "intake_submission": submission,
            "version": run.version + 1,
            "updated_at": clock.now(),
        }
    )
    return runs.save(revised, expected_version=run.version)


def _record_design_submission(
    runs: AdaptiveWizardRunRepository,
    run: AdaptiveWizardRun,
    submission: AdaptiveWizardSubmission,
    clock: Clock,
) -> AdaptiveWizardRun:
    if run.design_submission is not None:
        _assert_same_submission(run.design_submission, submission)
        return run
    if run.status is not AdaptiveRunStatus.DESIGN_OPEN:
        raise PipelineError(
            "adaptive_wizard",
            f"2차 제출을 기록할 수 없는 상태입니다: {run.status.value}",
            "run 상태를 조회한 뒤 재시도하세요.",
        )
    submitted = run.model_copy(
        update={
            "status": AdaptiveRunStatus.DESIGN_SUBMITTED,
            "design_submission": submission,
            "version": run.version + 1,
            "updated_at": clock.now(),
        }
    )
    return runs.save(submitted, expected_version=run.version)


def _require_run(runs: AdaptiveWizardRunRepository, run_id: str) -> AdaptiveWizardRun:
    run = runs.find_by_id(run_id)
    if run is None:
        raise PipelineError(
            "adaptive_wizard",
            "Wizard run을 찾을 수 없습니다.",
            "반환된 run_id를 그대로 사용하거나 새 Wizard를 시작하세요.",
        )
    return run


def _validate_project_root(project_root: str) -> None:
    if not project_root.strip() or not is_absolute_path(project_root):
        raise PipelineError(
            "adaptive_wizard",
            "project_root는 절대 경로여야 합니다.",
            "대상 프로젝트의 절대 경로를 사용하세요.",
        )


def _assert_same_start_request(existing: AdaptiveWizardRun, requested: AdaptiveWizardRun) -> None:
    if (
        existing.user_request != requested.user_request
        or existing.project_root != requested.project_root
    ):
        raise PipelineError(
            "adaptive_wizard",
            "같은 request_key가 다른 요청 또는 프로젝트 경로에 사용됐습니다.",
            "새 작업에는 새 request_key를 사용하세요.",
        )
    if existing.source_plan != requested.source_plan:
        raise PipelineError(
            "source_plan",
            "같은 request_key로 시작한 뒤 기획안 원본이 바뀌었습니다.",
            "바뀐 기획안으로 만들려면 새 request_key로 시작하세요.",
        )
    requested_policy = requested.requested_write_policy
    existing_policy = existing.requested_write_policy or existing.write_policy
    if requested_policy is not None and existing_policy is not requested_policy:
        raise PipelineError(
            "adaptive_wizard",
            "같은 request_key에서 최초 파일 반영 정책을 변경할 수 없습니다.",
            "기존 정책을 그대로 재시도하거나 새 request_key로 Wizard를 시작하세요.",
        )


def _assert_same_questions(
    existing: list[AdaptiveWizardQuestion], requested: list[AdaptiveWizardQuestion]
) -> None:
    if [item.model_dump(mode="json") for item in existing] != [
        item.model_dump(mode="json") for item in requested
    ]:
        raise PipelineError(
            "adaptive_wizard",
            "같은 run_id의 2차 질문은 변경할 수 없습니다.",
            "기존 질문을 그대로 다시 사용하거나 새 request_key로 새 Wizard를 시작하세요.",
        )


def _assert_same_submission(
    existing: AdaptiveWizardSubmission | None, requested: AdaptiveWizardSubmission
) -> None:
    if existing is None or existing.payload_sha256 != requested.payload_sha256:
        raise PipelineError(
            "adaptive_wizard",
            "같은 단계에 다른 제출본을 다시 기록할 수 없습니다.",
            "현재 run 상태를 조회하고 필요한 경우 새 Wizard를 시작하세요.",
        )


def _string_answers(
    answers: Mapping[str, str | list[str] | AdaptiveWizardSelectionAnswer],
) -> dict[str, str]:
    return {key: _string_answer(value) for key, value in answers.items()}


def _string_answer(value: str | list[str] | AdaptiveWizardSelectionAnswer) -> str:
    if isinstance(value, AdaptiveWizardSelectionAnswer):
        values = [*value.selected]
        if value.other_text is not None:
            values.append(f"기타: {value.other_text}")
        return ", ".join(values)
    return ", ".join(value) if isinstance(value, list) else value


_DOMAIN_PROJECT_TYPES = {
    "communication": ProjectType.MESSENGER,
    "community": ProjectType.MESSENGER,
    "commerce": ProjectType.SHOPPING_MALL,
    "content_publishing": ProjectType.BLOG,
    "content": ProjectType.BLOG,
}


def _resolve_project_type(view: IntakeView, intake: Mapping[str, str]) -> ProjectType:
    """Map the orthogonal intake classification to existing templates.

    Older persisted Runs contain ``project_type`` and continue to use it. Product
    apps classify a mobile-only surface before their domain hint so an Android
    app cannot be treated as a web blog. With several families selected the
    product app wins, then the first specialised family.
    """

    if "solution_family" not in intake:
        return ProjectType.coerce(intake.get("project_type"))
    if view.is_product:
        if view.mobile_only:
            return ProjectType.MOBILE_APP
        return next(
            (_DOMAIN_PROJECT_TYPES[item] for item in view.domains if item in _DOMAIN_PROJECT_TYPES),
            ProjectType.ETC,
        )
    for family, project_type in (
        ("developer_tool", ProjectType.MCP_SERVER),
        ("ml_system", ProjectType.ML_PROJECT),
        ("data_pipeline", ProjectType.DATA_PIPELINE),
    ):
        if family in view.families:
            return project_type
    return ProjectType.ETC


def _seed_template_answers(required_fields: list[str], view: IntakeView) -> dict[str, str]:
    defaults = {
        "platform": _platform_for_intake(view),
        "purpose": view.goal or "핵심 흐름을 완성한다.",
        "tech_stack": view.tech_stack,
        "auth_method": "없음",
        "realtime": "불필요",
        "interface": "MCP 도구",
        "runtime": "Python",
        "distribution": "소스 직접",
        "data_source": "CSV/파일",
        "task_type": "탐색 분석",
        "deployment_target": "배치 파이프라인",
    }
    return {field: defaults[field] for field in required_fields}


def _platform_for_intake(view: IntakeView) -> str:
    surfaces = set(view.surfaces)
    if view.has_web or not surfaces & MOBILE_SURFACES:
        return "웹"
    if "cross_platform_app" in surfaces or {"android_app", "ios_app"} <= surfaces:
        return "크로스플랫폼 모바일"
    return "Android" if "android_app" in surfaces else "iOS"


def _resolve_tech_stack(default_stack: dict[str, str], view: IntakeView) -> dict[str, str]:
    if view.uses_ai_stack:
        return dict(default_stack)
    return {"사용자 지정": view.tech_stack}


def _recommended_stack_decision(view: IntakeView) -> list[RecommendedDecision]:
    if not view.uses_ai_stack:
        return []
    return [
        RecommendedDecision(
            field="tech_stack",
            value="유형 기본 권장안",
            reason="1차 Wizard에서 AI 권장안 사용을 선택했습니다.",
            source="recommended_default",
            confidence="medium",
        )
    ]


_PACKAGE_READY_STATUSES = {
    AdaptiveRunStatus.DRAFT_READY,
    AdaptiveRunStatus.CANDIDATE_VALIDATED,
    AdaptiveRunStatus.PREVIEW_READY,
    AdaptiveRunStatus.CONFLICTED,
    AdaptiveRunStatus.APPLIED,
}
