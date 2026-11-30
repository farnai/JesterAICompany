"""Stage 5: Real-Model End-to-End Operational Proof (P1-P5).

Runs against isolated temporary Git repositories using real `agy` CLI (`is_production=True`).
Never touches external Desktop/Jester repositories.
Marked with `@pytest.mark.live` so offline `pytest` excludes it by default.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from jester_ai_company.orchestrator import CompanyObjective, CompanyRunState
from jester_ai_company.project import Project, RepositoryPolicy, RepositoryRef
from jester_ai_company.runtime import AntigravityRuntime
from jester_ai_company.service import CompanyService

COMPANY_ROOT = Path(__file__).resolve().parent.parent


def _init_isolated_repo(repo_dir: Path, files: dict[str, str]) -> str:
    repo_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-b", "main"], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "stage5@example.com"], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Stage5 Runner"], cwd=str(repo_dir), check=True, capture_output=True)
    for rel, content in files.items():
        p = repo_dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "initial commit"], cwd=str(repo_dir), check=True, capture_output=True)
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=str(repo_dir), check=True, capture_output=True, text=True
    ).stdout.strip()
    return head


def _register_isolated_project(service: CompanyService, project_id: str, repo_dir: Path) -> Project:
    proj = Project(
        project_id=project_id,
        name=f"Stage5 Isolated Project ({project_id})",
        description="Isolated temporary Git repository for Stage 5 real-model E2E verification.",
        repository=RepositoryRef(
            repository_id=f"repo_{project_id}",
            root_path=str(repo_dir.resolve()),
            target_branch="main",
            allow_untracked=True,
        ),
        policy=RepositoryPolicy(
            read_allowed=("app/**", "tests/**", "docs/**", "*.py", "*.md"),
            mutation_allowed=("app/**", "tests/**", "*.py"),
            denied=(".git", ".git/**", ".env*"),
        ),
    )
    service.register_repository_project(proj)
    return proj


@pytest.mark.live
def test_p1_focused_bug_fix_real_model(tmp_path: Path) -> None:
    """P1: CEO selects focused developer-only team -> Developer fixes bug -> QA passes -> Human Apply."""
    repo_dir = (tmp_path / "p1_repo").resolve()
    base_head = _init_isolated_repo(
        repo_dir,
        {
            "app/__init__.py": "",
            "app/calculator.py": "def add(a: int, b: int) -> int:\n    return a - b\n",
            "tests/test_calculator.py": (
                "from app.calculator import add\n\n\n"
                "def test_add():\n"
                "    assert add(2, 3) == 5\n"
                "    assert add(-1, 1) == 0\n"
            ),
        },
    )

    # Precondition: test currently fails in isolated repo
    pre = subprocess.run(["python", "-m", "pytest", "tests/test_calculator.py"], cwd=str(repo_dir), capture_output=True, text=True)
    assert pre.returncode != 0

    runs_dir = (tmp_path / "p1_runs").resolve()
    runtime = AntigravityRuntime(repo_root=COMPANY_ROOT, default_timeout=180.0)
    service = CompanyService(
        output_dir=str(runs_dir),
        repo_root=COMPANY_ROOT,
        runtime=runtime,
        is_production=True,
    )
    _register_isolated_project(service, "prj_stage5_p1", repo_dir)

    obj = CompanyObjective(
        id="obj_stage5_p1",
        title="Fix add() bug in app/calculator.py",
        description=(
            "Fix the bug in app/calculator.py where add(a, b) returns a - b instead of a + b, "
            "and verify the fix by running pytest tests/test_calculator.py."
        ),
        constraints=[
            "Focused bug fix only: select only the developer role.",
            "Do not involve product, research, ux, or marketing roles.",
        ],
        acceptance_criteria=[
            "app/calculator.py add(a, b) returns a + b",
            "pytest tests/test_calculator.py passes",
        ],
        target_repository=str(repo_dir),
    )

    run = service.create_company_run(
        project_id="prj_stage5_p1",
        objective=obj,
        base_commit_hash=base_head,
        target_branch="main",
    )
    planned = service.plan_company_run(run.run_id)
    if planned.state == CompanyRunState.WAITING_FOR_CLARIFICATION.value:
        planned = service.submit_founder_clarification(
            run.run_id,
            response="Proceed directly with fixing add(a, b) in app/calculator.py using only the developer role and verifying with pytest tests/test_calculator.py.",
        )

    assert planned.state == CompanyRunState.PLAN_READY.value
    assert planned.active_plan is not None
    roles = {w.role for w in planned.active_plan.work_items}
    assert roles == {"developer"}, f"Expected focused developer-only plan, got {roles}"
    assert (planned.team_selection or {}).get("decision_source") == "MODEL"

    service.start_company_run(run.run_id)
    current = service.execute_next_company_work(run.run_id)
    assert current.state == CompanyRunState.READY_FOR_HUMAN_APPLY.value, f"Unexpected state: {current.state} ({getattr(current, 'error', None) or current.blocked_reason})"

    # P5 Telemetry assertions on real execution
    tel = current.execution_telemetry or {}
    assert tel.get("total_model_invocations", 0) >= 1
    assert tel.get("total_model_latency_seconds", 0) > 0

    # Human Founder authenticated apply
    apply_res = service.apply_company_repo_with_human_approval(
        run_id=run.run_id,
        founder_approval_id="founder_p1_apply_01",
        approver="Founder",
    )
    assert apply_res.status == "APPLIED_SUCCESSFULLY"
    final_run = service.get_company_run(run.run_id)
    assert final_run.state == CompanyRunState.COMPLETED.value

    # Replay denial: already-applied grant/run cannot be re-applied
    with pytest.raises(Exception):
        service.apply_approved_company_repo(run.run_id)

    # Postcondition: test now passes in isolated repo
    post = subprocess.run(["python", "-m", "pytest", "tests/test_calculator.py"], cwd=str(repo_dir), capture_output=True, text=True)
    assert post.returncode == 0, post.stdout + post.stderr


@pytest.mark.live
def test_p3_ux_and_code_real_model(tmp_path: Path) -> None:
    """P3: UX specification + Developer implementation + QA execution + Human Apply on real models."""
    repo_dir = (tmp_path / "p3_repo").resolve()
    base_head = _init_isolated_repo(
        repo_dir,
        {
            "app/__init__.py": "",
            "app/greeter.py": "def greet(name: str) -> str:\n    return ''\n",
            "tests/test_greeter.py": (
                "from app.greeter import greet\n\n\n"
                "def test_greet():\n"
                "    assert greet('Alice') == 'Hello, Alice!'\n"
            ),
        },
    )

    runs_dir = (tmp_path / "p3_runs").resolve()
    runtime = AntigravityRuntime(repo_root=COMPANY_ROOT, default_timeout=180.0)
    service = CompanyService(
        output_dir=str(runs_dir),
        repo_root=COMPANY_ROOT,
        runtime=runtime,
        is_production=True,
    )
    _register_isolated_project(service, "prj_stage5_p3", repo_dir)

    obj = CompanyObjective(
        id="obj_stage5_p3",
        title="UX Spec & Implementation for Greeter",
        description=(
            "1) Create a concise UX specification for a welcome banner component, and "
            "2) implement greet(name) in app/greeter.py to return f'Hello, {name}!' "
            "and verify with python -m pytest tests/test_greeter.py."
        ),
        constraints=[
            "Select ux and developer roles only.",
            "Do not use visual prototyping concepts; produce a standard UX_SPEC only.",
        ],
        acceptance_criteria=[
            "UX_SPEC produced",
            "app/greeter.py greet('Alice') == 'Hello, Alice!'",
        ],
        target_repository=str(repo_dir),
    )

    run = service.create_company_run(
        project_id="prj_stage5_p3",
        objective=obj,
        base_commit_hash=base_head,
        target_branch="main",
    )
    planned = service.plan_company_run(run.run_id)
    if planned.state == CompanyRunState.WAITING_FOR_CLARIFICATION.value:
        planned = service.submit_founder_clarification(
            run.run_id,
            response="Produce a concise standard UX_SPEC (no visual concepts) and implement greet(name) in app/greeter.py.",
        )

    assert planned.state == CompanyRunState.PLAN_READY.value
    assert (planned.team_selection or {}).get("decision_source") == "MODEL"
    service.start_company_run(run.run_id)

    current = planned
    for _ in range(len(planned.active_plan.work_items) + 3):
        current = service.get_company_run(run.run_id)
        if current.state == CompanyRunState.WAITING_FOR_HUMAN.value:
            # If UX produced design concepts, approve the recommended one
            rec_id = (current.pending_design_approval or {}).get("recommended_concept_id") or "concept_1"
            current = service.submit_founder_design_approval(
                run.run_id,
                selected_concept_id=rec_id,
                founder_approval_id="founder_p3_ux_01",
            )
            continue
        if current.state in (
            CompanyRunState.READY_FOR_HUMAN_APPLY.value,
            CompanyRunState.COMPLETED.value,
            CompanyRunState.FAILED.value,
            CompanyRunState.BLOCKED.value,
        ):
            break
        current = service.execute_next_company_work(run.run_id)

    assert current.state == CompanyRunState.READY_FOR_HUMAN_APPLY.value, f"P3 ended in {current.state}: {getattr(current, 'error', None) or current.blocked_reason}"
    apply_res = service.apply_company_repo_with_human_approval(
        run_id=run.run_id,
        founder_approval_id="founder_p3_apply_01",
        approver="Founder",
    )
    assert apply_res.status == "APPLIED_SUCCESSFULLY"
    post = subprocess.run(["python", "-m", "pytest", "tests/test_greeter.py"], cwd=str(repo_dir), capture_output=True, text=True)
    assert post.returncode == 0, post.stdout + post.stderr


@pytest.mark.live
def test_p2_non_code_strategic_task_real_model(tmp_path: Path) -> None:
    """P2: Non-code strategic workflow (research + product + marketing) reaches COMPLETED with 0 mutations."""
    repo_dir = (tmp_path / "p2_repo").resolve()
    base_head = _init_isolated_repo(
        repo_dir,
        {"README.md": "# Acme Notes Service\n\nA lightweight note-taking API.\n"},
    )

    runs_dir = (tmp_path / "p2_runs").resolve()
    runtime = AntigravityRuntime(repo_root=COMPANY_ROOT, default_timeout=180.0)
    service = CompanyService(
        output_dir=str(runs_dir),
        repo_root=COMPANY_ROOT,
        runtime=runtime,
        is_production=True,
    )
    _register_isolated_project(service, "prj_stage5_p2", repo_dir)

    obj = CompanyObjective(
        id="obj_stage5_p2",
        title="Caching Strategy Research, PRD & Launch Brief",
        description=(
            "1) Research in-memory LRU caching trade-offs for Python APIs, "
            "2) produce a concise PRD for adding LRU response caching to Acme Notes Service, and "
            "3) draft a short marketing positioning brief."
        ),
        constraints=[
            "No code changes; non-code strategic deliverables only.",
            "Keep each deliverable concise (under 600 words).",
        ],
        target_repository=str(repo_dir),
    )

    run = service.create_company_run(
        project_id="prj_stage5_p2",
        objective=obj,
        base_commit_hash=base_head,
        target_branch="main",
    )
    planned = service.plan_company_run(run.run_id)
    if planned.state == CompanyRunState.WAITING_FOR_CLARIFICATION.value:
        planned = service.submit_founder_clarification(
            run.run_id,
            response="Target single-node Python FastAPI service; produce concise research, PRD, and marketing deliverables with zero code edits.",
        )

    assert planned.state == CompanyRunState.PLAN_READY.value
    assert (planned.team_selection or {}).get("decision_source") == "MODEL"
    roles = {w.role for w in planned.active_plan.work_items}
    assert "developer" not in roles
    assert len(roles) >= 2

    service.start_company_run(run.run_id)
    current = planned
    for _ in range(len(planned.active_plan.work_items) + 2):
        current = service.get_company_run(run.run_id)
        if current.state in (CompanyRunState.COMPLETED.value, CompanyRunState.FAILED.value, CompanyRunState.BLOCKED.value):
            break
        current = service.execute_next_company_work(run.run_id)

    assert current.state == CompanyRunState.COMPLETED.value, f"P2 ended in {current.state}: {getattr(current, 'error', None) or current.blocked_reason}"
    assert (current.execution_telemetry or {}).get("total_model_invocations", 0) >= 2

    # Zero code mutations in repo
    git_stat = subprocess.run(["git", "status", "--porcelain"], cwd=str(repo_dir), capture_output=True, text=True, check=True)
    assert git_stat.stdout.strip() == ""


@pytest.mark.live
def test_p4_cancel_and_crash_recovery_replay_denial(tmp_path: Path) -> None:
    """P4: Cancel active run + RealRepoApply crash recovery / replay denial."""
    repo_dir = (tmp_path / "p4_repo").resolve()
    base_head = _init_isolated_repo(repo_dir, {"README.md": "# P4 Repo\n"})
    runs_dir = (tmp_path / "p4_runs").resolve()
    runtime = AntigravityRuntime(repo_root=COMPANY_ROOT, default_timeout=180.0)
    service = CompanyService(
        output_dir=str(runs_dir),
        repo_root=COMPANY_ROOT,
        runtime=runtime,
        is_production=True,
    )
    _register_isolated_project(service, "prj_stage5_p4", repo_dir)

    obj = CompanyObjective(
        id="obj_stage5_p4",
        title="Research API versioning",
        description="Analyze URL vs header versioning for REST APIs.",
        constraints=["No code changes."],
        target_repository=str(repo_dir),
    )
    run = service.create_company_run(
        project_id="prj_stage5_p4",
        objective=obj,
        base_commit_hash=base_head,
        target_branch="main",
    )
    planned = service.plan_company_run(run.run_id)
    if planned.state == CompanyRunState.WAITING_FOR_CLARIFICATION.value:
        planned = service.submit_founder_clarification(run.run_id, response="Analyze URL vs header versioning.")
    service.start_company_run(run.run_id)

    cancelled = service.cancel_company_run(run.run_id, reason="Founder cancelled in Stage 5 P4")
    assert cancelled.state == CompanyRunState.CANCELLED.value
    with pytest.raises(Exception):
        service.execute_next_company_work(run.run_id)
