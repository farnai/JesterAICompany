"""Stage 2 Regression, Concurrency, Crash Recovery & Negative Security Tests.

Covers all Stage 2 defects from docs/audit/REMEDIATION_PLAN_V2.md:
- DEF-007 (AUDIT-BUG-01): UI_UX_CHANGE ['ux', 'developer'] without Product node
- DEF-008 (AUDIT-BUG-02): 3-artifact Developer Planning (PRD + UX_SPEC + UX_PROTOTYPE)
- DEF-009: Control Center /design-approval & /design-reject (auth + E2E resume)
- DEF-015 (AUDIT-SCEN-08): Concurrent POST /api/company-runs mutex (1x 201, 4x 409)
- DEF-016 (AUDIT-SCEN-11): CompanyRunState.CANCELLED, POST /cancel + mid-run /clarify resume
- DEF-020 (AUDIT-BUG-07, AUDIT-BUG-08, AUDIT-SCEN-09B): Project.tasks fix, idempotent
  EXACT_APPROVED_PATCH_PRESENT recovery, stale-PID lock reclaim vs live-PID lock block
- DEF-025: Windows worktree remove retry/backoff & kill_process_tree exit-code 128 handling
- DEF-026: Legacy TaskExecutor DeprecationWarning
"""

from concurrent.futures import ThreadPoolExecutor
import hashlib
import http.client
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from unittest.mock import MagicMock, patch
import warnings

import pytest

from jester_ai_company.authority import FounderDecisionType
from jester_ai_company.context import CompanyObjective
from jester_ai_company.control_center import (
    ACTIVE_RUN_WORKERS,
    create_server,
    unregister_active_worker,
)
from jester_ai_company.core import (
    Artifact,
    ArtifactInputRef,
    ArtifactType,
    HandoffPolicyError,
    RunStatus,
    TaskStatus,
)
from jester_ai_company.developer_inputs import (
    DeveloperInputMode,
    resolve_developer_upstream_requirements,
    validate_developer_input_artifacts,
)
from jester_ai_company.design_concept import DesignConcept
from jester_ai_company.engineering_pipeline import (
    EngineeringPipelineAdapter,
    EngineeringPreconditionError,
)
from jester_ai_company.execution import TaskExecutor
from jester_ai_company.orchestrator import (
    CEOOrchestrationPlan,
    CEOPlannedWorkItem,
    CompanyRunState,
    TransitionPolicyError,
    WorkItemState,
)
from jester_ai_company.real_repo_apply import (
    ConcurrentApplyError,
    CrashRecoveryBlockError,
    CrashStateClassification,
    GrantReplayedError,
    RealRepoApplyLock,
    RealRepoApplyStatus,
    classify_crash_state,
)
from jester_ai_company.runtime import (
    AgentExecutionResult,
    bind_runtime_run_context,
    cancel_subprocesses_for_run,
    clear_runtime_run_cancellation,
    kill_process_tree,
)
from jester_ai_company.service import CompanyService
from jester_ai_company.worktree import WorktreeManager, run_git


def _init_git_repo(repo_dir: Path) -> str:
    repo_dir.mkdir(parents=True, exist_ok=True)
    run_git(["init"], cwd=repo_dir)
    run_git(["config", "user.email", "stage2@test.local"], cwd=repo_dir)
    run_git(["config", "user.name", "Stage2 Test"], cwd=repo_dir)
    (repo_dir / "app.py").write_text("def greet():\n    return 'hello'\n", encoding="utf-8")
    run_git(["add", "app.py"], cwd=repo_dir)
    run_git(["commit", "-m", "initial"], cwd=repo_dir)
    code, out, _ = run_git(["rev-parse", "HEAD"], cwd=repo_dir)
    assert code == 0
    return out.strip()


def _http_json(
    port: int,
    method: str,
    path: str,
    body: dict | None = None,
    *,
    auth_token: str | None = None,
    csrf_token: str | None = None,
    origin: str | None = None,
) -> tuple[int, dict]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    headers: dict[str, str] = {"Host": f"127.0.0.1:{port}"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    if auth_token:
        headers["X-Jester-Control-Token"] = auth_token
    if csrf_token:
        headers["X-Jester-CSRF-Token"] = csrf_token
    if origin:
        headers["Origin"] = origin
    raw_body = json.dumps(body).encode("utf-8") if body is not None else None
    conn.request(method, path, body=raw_body, headers=headers)
    resp = conn.getresponse()
    data = resp.read().decode("utf-8", errors="replace")
    conn.close()
    try:
        parsed = json.loads(data) if data else {}
    except json.JSONDecodeError:
        parsed = {"raw": data}
    return resp.status, parsed


def _start_test_server(tmp_path: Path, service: CompanyService | None = None):
    svc = service or CompanyService(output_dir=str(tmp_path / ".runs"))
    server = create_server(host="127.0.0.1", port=0, service=svc, load_history=False)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, port, svc


# ==============================================================================
# DEF-007 (AUDIT-BUG-01) & DEF-008 (AUDIT-BUG-02): Acyclic DeveloperInputContract
# ==============================================================================

class TestDEF007AndDEF008DeveloperInputContract:

    def test_audit_bug_01_ui_ux_change_ux_only_resolves_without_product_crash(self, tmp_path: Path):
        """UI_UX_CHANGE plan with ['ux', 'developer'] (no Product) resolves to UX_ONLY and runs planning."""
        target_repo = tmp_path / "target_repo"
        _init_git_repo(target_repo)
        runs_dir = tmp_path / ".runs"
        runs_dir.mkdir()
        svc = CompanyService(output_dir=str(runs_dir))
        svc.create_project("proj_ui", "UI Project")

        obj = CompanyObjective(
            id="obj_ui_1",
            title="Polish onboarding button styling",
            description="Adjust spacing and contrast on primary CTA",
            target_repository=str(target_repo),
            project_id="proj_ui",
        )
        run = svc.create_company_run(obj, project_id="proj_ui")
        wi_ux = CEOPlannedWorkItem(
            work_item_id="wi_ux_1",
            role="ux",
            objective="Specify button spacing and contrast",
            depends_on=[],
        )
        wi_dev = CEOPlannedWorkItem(
            work_item_id="wi_dev_1",
            role="developer",
            objective="Implement button spacing updates",
            depends_on=["wi_ux_1"],
        )
        plan = CEOOrchestrationPlan(
            plan_id="plan_ui_1",
            objective_id=obj.id,
            version=1,
            work_items=[wi_ux, wi_dev],
            task_category="UI_UX_CHANGE",
            allow_direct_developer=False,
        )
        run.active_plan = plan
        run.team_selection = {"task_category": "UI_UX_CHANGE", "selected_roles": ["ux", "developer"]}
        run.work_item_states = {
            "wi_ux_1": WorkItemState.COMPLETED.value,
            "wi_dev_1": WorkItemState.READY.value,
        }
        run.state = CompanyRunState.RUNNING.value

        # Verify pure resolver first
        upstream = resolve_developer_upstream_requirements(plan, wi_dev, team_selection=run.team_selection)
        assert upstream.mode == DeveloperInputMode.UX_ONLY
        assert upstream.require_product is False
        assert upstream.require_ux is True
        assert upstream.missing_roles == ()

        # Create verified UX artifact on disk
        ux_file = runs_dir / "ux_spec.md"
        ux_file.write_text("# UX Spec\nUse 12px padding.\n", encoding="utf-8")
        ux_task = svc.create_task("proj_ui", "UX Spec Task", "Specify CTA", required_roles=["ux"])
        ux_run = ux_task.create_run()
        ux_art = Artifact(
            id="art_ux_1",
            run_id=ux_run.id,
            name="ux_spec.md",
            path="ux_spec.md",
            artifact_type=ArtifactType.UX_SPECIFICATION.value,
            producer_role="ux",
            sha256=hashlib.sha256(ux_file.read_bytes()).hexdigest(),
            durable=True,
        )
        ux_run.artifacts.append(ux_art)
        ux_run.complete(RunStatus.SUCCESS.value)
        ux_task.complete(TaskStatus.COMPLETED.value, "UX done")
        wi_ux.task_id = ux_task.id

        # Execute adapter up through developer planning (mock runtime so no live LLM needed)
        dev_plan_json = json.dumps({
            "schema_version": "1.0",
            "status": "completed",
            "summary": "Plan to adjust button padding",
            "implementation_plan": ["Update app.py button spacing"],
            "files_to_modify": [{"path": "app.py", "reason": "Adjust CTA spacing"}],
            "files_to_create": [],
            "dependencies": [],
            "commands_to_run": [],
            "verification_plan": ["Run unit tests"],
            "verification_actions": [{"action_type": "pytest", "target": "tests/", "purpose": "verify"}],
            "risks": [],
            "assumptions": [],
            "open_questions": [],
        })
        captured_modes = []
        original_plan_exec = svc.execute_developer_planning_task

        def spy_plan_exec(task_id, project_id=None, **kwargs):
            t = svc.get_task(task_id, project_id=project_id)
            captured_modes.append(t.metadata.get("developer_input_mode"))
            # Invoke real execute_developer_planning_task with mocked runtime
            return original_plan_exec(task_id, project_id=project_id, target_repo=target_repo)

        adapter = EngineeringPipelineAdapter(svc)
        with patch.object(svc, "execute_developer_planning_task", side_effect=spy_plan_exec), patch.object(
            svc.runtime,
            "execute",
            return_value=AgentExecutionResult(
                agent="developer",
                success=True,
                stdout=f"```json\n{dev_plan_json}\n```",
                stderr="",
                exit_code=0,
                duration_ms=5.0,
            ),
        ), patch.object(
            svc,
            "execute_bounded_developer_mutation",
            side_effect=RuntimeError("STOP_AFTER_PLANNING_PROOF"),
        ):
            with pytest.raises(RuntimeError, match="STOP_AFTER_PLANNING_PROOF"):
                adapter.execute_developer_work(run, wi_dev)

        assert captured_modes == [DeveloperInputMode.UX_ONLY.value]

    def test_full_feature_without_product_still_fails_closed(self):
        """Strict full-feature plans without direct-allowed MUST still enforce Product + UX Fan-In."""
        wi_ux = CEOPlannedWorkItem(work_item_id="wi_ux", role="ux", objective="UX", depends_on=[])
        wi_dev = CEOPlannedWorkItem(work_item_id="wi_dev", role="developer", objective="Dev", depends_on=["wi_ux"])
        plan = CEOOrchestrationPlan(
            plan_id="plan_full",
            objective_id="obj_full",
            version=1,
            work_items=[wi_ux, wi_dev],
            task_category="LARGE_FEATURE",
            allow_direct_developer=False,
        )
        upstream = resolve_developer_upstream_requirements(plan, wi_dev)
        assert upstream.mode == DeveloperInputMode.FULL_FAN_IN
        assert "product" in upstream.missing_roles

    def test_audit_bug_02_three_artifacts_with_ux_prototype_accepted(self, tmp_path: Path):
        """PRD + UX_SPEC + UX_PROTOTYPE (3 artifacts) passes validate_developer_input_artifacts & service planning."""
        target_repo = tmp_path / "repo"
        _init_git_repo(target_repo)
        runs_dir = tmp_path / ".runs"
        runs_dir.mkdir()
        svc = CompanyService(output_dir=str(runs_dir))
        svc.create_project("proj_3a", "Three Artifact Project")

        p_f = runs_dir / "prd.md"
        p_f.write_text("# PRD\nFeature spec\n", encoding="utf-8")
        u_f = runs_dir / "ux.md"
        u_f.write_text("# UX\nFlow spec\n", encoding="utf-8")
        proto_f = runs_dir / "proto.html"
        proto_f.write_text("<html><body>Mockup</body></html>", encoding="utf-8")

        t_p = svc.create_task("proj_3a", "PRD", "PRD", required_roles=["product"])
        r_p = t_p.create_run()
        a_p = Artifact(id="a_p", run_id=r_p.id, name="prd.md", path="prd.md", artifact_type=ArtifactType.SPECIFICATION.value, producer_role="product", sha256=hashlib.sha256(p_f.read_bytes()).hexdigest(), durable=True)
        r_p.artifacts.append(a_p)
        r_p.complete(RunStatus.SUCCESS.value)
        t_p.complete(TaskStatus.COMPLETED.value, "done")

        t_u = svc.create_task("proj_3a", "UX", "UX", required_roles=["ux"])
        r_u = t_u.create_run()
        a_u = Artifact(id="a_u", run_id=r_u.id, name="ux.md", path="ux.md", artifact_type=ArtifactType.UX_SPECIFICATION.value, producer_role="ux", sha256=hashlib.sha256(u_f.read_bytes()).hexdigest(), durable=True)
        a_proto = Artifact(id="a_proto", run_id=r_u.id, name="proto.html", path="proto.html", artifact_type=ArtifactType.UX_PROTOTYPE.value, producer_role="ux", sha256=hashlib.sha256(proto_f.read_bytes()).hexdigest(), durable=True)
        r_u.artifacts.extend([a_u, a_proto])
        r_u.complete(RunStatus.SUCCESS.value)
        t_u.complete(TaskStatus.COMPLETED.value, "done")

        dev_task = svc.create_task("proj_3a", "Dev Plan", "Plan feature", required_roles=["developer"])
        svc.attach_input_artifact(dev_task.id, a_p.id, project_id="proj_3a")
        svc.attach_input_artifact(dev_task.id, a_u.id, project_id="proj_3a")
        svc.attach_input_artifact(dev_task.id, a_proto.id, project_id="proj_3a")

        dev_plan_json = json.dumps({
            "schema_version": "1.0",
            "status": "completed",
            "summary": "Planned with visual prototype",
            "implementation_plan": ["Implement visual prototype layout"],
            "files_to_modify": [{"path": "app.py", "reason": "Implement prototype"}],
            "files_to_create": [],
            "dependencies": [],
            "commands_to_run": [],
            "verification_plan": ["Run unit tests"],
            "risks": [],
            "assumptions": [],
            "open_questions": [],
        })
        with patch.object(
            svc.runtime,
            "execute",
            return_value=AgentExecutionResult(
                agent="developer",
                success=True,
                stdout=f"```json\n{dev_plan_json}\n```",
                stderr="",
                exit_code=0,
                duration_ms=5.0,
            ),
        ):
            dev_run = svc.execute_developer_planning_task(dev_task.id, project_id="proj_3a", target_repo=target_repo)

        assert dev_run.status == RunStatus.SUCCESS.value
        assert any(a.artifact_type == ArtifactType.DEVELOPER_PLAN_REPORT.value for a in dev_run.artifacts)

    def test_three_non_prototype_artifacts_rejected(self):
        """3 artifacts without a UX_PROTOTYPE/DESIGN_CONCEPT must still be rejected."""
        a1 = Artifact(id="a1", run_id="r1", name="p1.md", path="p1.md", artifact_type=ArtifactType.SPECIFICATION.value, producer_role="product", sha256="x", durable=True)
        a2 = Artifact(id="a2", run_id="r1", name="p2.md", path="p2.md", artifact_type=ArtifactType.SPECIFICATION.value, producer_role="product", sha256="y", durable=True)
        a3 = Artifact(id="a3", run_id="r1", name="u1.md", path="u1.md", artifact_type=ArtifactType.UX_SPECIFICATION.value, producer_role="ux", sha256="z", durable=True)
        refs = [ArtifactInputRef(artifact_id=a.id, run_id="r1", sha256=a.sha256, producer_role=a.producer_role) for a in (a1, a2, a3)]
        with pytest.raises(HandoffPolicyError):
            validate_developer_input_artifacts("t_dev", refs, [a1, a2, a3], allow_direct=False)


# ==============================================================================
# DEF-009, DEF-015, DEF-016: Control Center Mutex, Design Approval, Cancel & Resume
# ==============================================================================

class TestStage2ControlCenterEndpointsAndConcurrency:

    def test_audit_scen_08_concurrent_company_run_creation_mutex(self, tmp_path: Path):
        """5 concurrent POST /api/company-runs must yield EXACTLY 1x 201 and 4x 409 Conflict."""
        server, port, svc = _start_test_server(tmp_path)
        origin = f"http://127.0.0.1:{port}"
        gate = threading.Event()

        def slow_plan(run_id: str):
            gate.wait(timeout=3.0)
            run = svc.get_company_run(run_id)
            if run.state == CompanyRunState.CREATED.value:
                run.transition_to(CompanyRunState.PLANNING)
            run.transition_to(CompanyRunState.WAITING_FOR_CLARIFICATION)
            svc.save_company_run(run)
            return run

        try:
            with patch.object(svc, "plan_company_run", side_effect=slow_plan):
                def fire(idx: int):
                    return _http_json(
                        port,
                        "POST",
                        "/api/company-runs",
                        {"title": f"Concurrent Objective {idx}", "project_id": "prj_jester", "auto_run": True},
                        auth_token=server.auth_token,
                        csrf_token=server.csrf_token,
                        origin=origin,
                    )

                with ThreadPoolExecutor(max_workers=5) as pool:
                    results = list(pool.map(fire, range(5)))

            statuses = sorted(code for code, _ in results)
            assert statuses == [201, 409, 409, 409, 409], f"Expected 1x 201 and 4x 409, got {statuses}"
        finally:
            gate.set()
            time.sleep(0.1)
            for rid in list(ACTIVE_RUN_WORKERS):
                unregister_active_worker(rid)
            server.shutdown()
            server.server_close()

    def test_def_009_design_approval_and_reject_auth_and_e2e_resume(self, tmp_path: Path):
        """Unauthenticated /design-approval & /design-reject -> 401; authenticated approves & resumes."""
        server, port, svc = _start_test_server(tmp_path)
        origin = f"http://127.0.0.1:{port}"
        try:
            obj = CompanyObjective(
                id="obj_des",
                title="Redesign dashboard",
                description="Redesign dashboard visual concepts",
                project_id="prj_jester",
            )
            run = svc.create_company_run(obj, project_id="prj_jester")
            run.transition_to(CompanyRunState.PLANNING)
            run.transition_to(CompanyRunState.WAITING_FOR_HUMAN)
            svc.save_company_run(run)

            # Negative security: unauthenticated MUST be 401
            st_unauth_app, _ = _http_json(
                port,
                "POST",
                f"/api/company-runs/{run.run_id}/design-approval",
                {"concept_id": "concept_a", "html_prototype_sha256": "aaa", "ux_spec_sha256": "bbb"},
                origin=origin,
            )
            assert st_unauth_app == 401

            st_unauth_rej, _ = _http_json(
                port,
                "POST",
                f"/api/company-runs/{run.run_id}/design-reject",
                {"reason": "nope"},
                origin=origin,
            )
            assert st_unauth_rej == 401

            # Authenticated design approval transitions WAITING_FOR_HUMAN -> RUNNING & invokes boundary resume
            resumed_calls = []

            def fake_resume(r_id: str, max_steps: int = 10):
                resumed_calls.append(r_id)
                r = svc.get_company_run(r_id)
                r.transition_to(CompanyRunState.READY_FOR_HUMAN_APPLY, is_code_workflow=True)
                svc.save_company_run(r)
                return r

            with patch.object(svc, "run_company_until_boundary", side_effect=fake_resume):
                st_ok, body = _http_json(
                    port,
                    "POST",
                    f"/api/company-runs/{run.run_id}/design-approval",
                    {
                        "concept_id": "concept_a",
                        "html_prototype_sha256": "a" * 64,
                        "ux_spec_sha256": "b" * 64,
                        "founder_id": "FounderAlice",
                        "sync": True,
                        "auto_run": True,
                    },
                    auth_token=server.auth_token,
                    csrf_token=server.csrf_token,
                    origin=origin,
                )

            assert st_ok == 200
            assert body["status"] == "DESIGN_APPROVED"
            assert body["founder_decision_id"].startswith("fdec_")
            assert resumed_calls == [run.run_id]
            assert body["run"]["state"] == CompanyRunState.READY_FOR_HUMAN_APPLY.value

            # Also verify /design-reject transitions WAITING_FOR_HUMAN -> BLOCKED (or WAITING_FOR_CLARIFICATION)
            run2 = svc.create_company_run(
                CompanyObjective(id="obj_des2", title="Redesign 2", description="Redesign 2 desc", project_id="prj_jester"),
                project_id="prj_jester",
            )
            run2.transition_to(CompanyRunState.PLANNING)
            run2.transition_to(CompanyRunState.WAITING_FOR_HUMAN)
            svc.save_company_run(run2)

            st_rej, body_rej = _http_json(
                port,
                "POST",
                f"/api/company-runs/{run2.run_id}/design-reject",
                {"reason": "Need darker palette", "request_revisions": True},
                auth_token=server.auth_token,
                csrf_token=server.csrf_token,
                origin=origin,
            )
            assert st_rej == 200
            assert body_rej["status"] == "DESIGN_REVISION_REQUESTED"
            assert body_rej["run"]["state"] == CompanyRunState.WAITING_FOR_CLARIFICATION.value
        finally:
            server.shutdown()
            server.server_close()

    def test_def_016_cancel_endpoint_and_mid_run_clarification_resume(self, tmp_path: Path):
        """Unauthenticated /cancel -> 401; authenticated /cancel terminates process & sets CANCELLED;
        mid-run /clarify resumes RUNNING worker."""
        server, port, svc = _start_test_server(tmp_path)
        origin = f"http://127.0.0.1:{port}"
        try:
            # 1. Cancel test with active subprocess termination proof
            run = svc.create_company_run(
                CompanyObjective(id="obj_can", title="Long task", description="Long running objective", project_id="prj_jester"),
                project_id="prj_jester",
            )
            run.transition_to(CompanyRunState.PLANNING)
            run.transition_to(CompanyRunState.PLAN_READY)
            run.transition_to(CompanyRunState.RUNNING)
            svc.save_company_run(run)

            st_unauth, _ = _http_json(
                port,
                "POST",
                f"/api/company-runs/{run.run_id}/cancel",
                {"reason": "stop"},
                origin=origin,
            )
            assert st_unauth == 401

            # Spawn a real harmless sleep subprocess bound to run.run_id to prove tree termination
            proc = subprocess.Popen(
                [sys.executable, "-c", "import time; time.sleep(30)"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            from jester_ai_company.runtime import _register_active_subprocess, _unregister_active_subprocess
            _register_active_subprocess(run.run_id, proc)
            try:
                st_can, body_can = _http_json(
                    port,
                    "POST",
                    f"/api/company-runs/{run.run_id}/cancel",
                    {"reason": "Founder aborted"},
                    auth_token=server.auth_token,
                    csrf_token=server.csrf_token,
                    origin=origin,
                )
                assert st_can == 200
                assert body_can["status"] == "CANCELLED"
                assert body_can["run"]["state"] == CompanyRunState.CANCELLED.value
                # Subprocess must exit promptly
                proc.wait(timeout=5.0)
                assert proc.poll() is not None

                # Cancelling again returns 409 Conflict (already terminal)
                st_again, _ = _http_json(
                    port,
                    "POST",
                    f"/api/company-runs/{run.run_id}/cancel",
                    {"reason": "again"},
                    auth_token=server.auth_token,
                    csrf_token=server.csrf_token,
                    origin=origin,
                )
                assert st_again == 409
            finally:
                _unregister_active_subprocess(run.run_id, proc)
                if proc.poll() is None:
                    proc.kill()
                clear_runtime_run_cancellation(run.run_id)

            # 2. Mid-run clarification resume test (RUNNING -> WAITING_FOR_CLARIFICATION -> /clarify -> worker resumes!)
            run_mid = svc.create_company_run(
                CompanyObjective(id="obj_mid", title="Mid-run clarify", description="Mid-run clarification test", project_id="prj_jester"),
                project_id="prj_jester",
            )
            wi1 = CEOPlannedWorkItem(work_item_id="wi_1", role="research", objective="Research", depends_on=[])
            wi2 = CEOPlannedWorkItem(work_item_id="wi_2", role="product", objective="Spec", depends_on=["wi_1"])
            run_mid.active_plan = CEOOrchestrationPlan(plan_id="plan_mid", objective_id="obj_mid", version=1, work_items=[wi1, wi2])
            run_mid.work_item_states = {
                "wi_1": WorkItemState.COMPLETED.value,
                "wi_2": WorkItemState.BLOCKED.value,
            }
            run_mid.transition_to(CompanyRunState.PLANNING)
            run_mid.transition_to(CompanyRunState.PLAN_READY)
            run_mid.transition_to(CompanyRunState.RUNNING)
            run_mid.transition_to(CompanyRunState.WAITING_FOR_CLARIFICATION)
            run_mid.clarification_request = {"question": "Confirm target persona"}
            svc.save_company_run(run_mid)

            resumed_event = threading.Event()

            def fake_mid_resume(r_id: str, max_steps: int = 10):
                resumed_event.set()
                return svc.get_company_run(r_id)

            with patch.object(svc, "run_company_until_boundary", side_effect=fake_mid_resume):
                st_clar, body_clar = _http_json(
                    port,
                    "POST",
                    f"/api/company-runs/{run_mid.run_id}/clarify",
                    {"response": "Enterprise buyers", "author": "Founder", "auto_run": True, "sync": False},
                    auth_token=server.auth_token,
                    csrf_token=server.csrf_token,
                    origin=origin,
                )
                assert st_clar == 200
                assert body_clar["status"] == "CLARIFIED"
                assert body_clar["run"]["state"] == CompanyRunState.RUNNING.value
                assert resumed_event.wait(timeout=3.0), "Mid-run clarification did NOT resume worker!"
        finally:
            server.shutdown()
            server.server_close()


# ==============================================================================
# DEF-020 (AUDIT-BUG-07, AUDIT-BUG-08, AUDIT-SCEN-09B): RealRepoApply Recovery & Locks
# ==============================================================================

class TestDEF020RealRepoApplyRecoveryAndLocks:

    def test_audit_scen_09b_stale_pid_lock_reclaimed_but_live_pid_blocked(self, tmp_path: Path):
        """Dead PID lock is recovered automatically; live PID lock still raises ConcurrentApplyError."""
        repo = tmp_path / "repo"
        _init_git_repo(repo)
        locks_dir = tmp_path / ".runs" / "locks"
        locks_dir.mkdir(parents=True)

        lock = RealRepoApplyLock(locks_dir=locks_dir, repo_root=repo, timeout_seconds=0.2)
        # Write a stale lock owned by a non-existent dead PID
        lock.lock_file.write_text(
            json.dumps({"pid": 999999, "proposal_id": "prop_dead", "target_repo": repo.as_posix()}),
            encoding="utf-8",
        )
        lock.acquire(proposal_id="prop_recovered")
        assert lock._acquired is True
        data = json.loads(lock.lock_file.read_text(encoding="utf-8"))
        assert data["pid"] == os.getpid()
        assert data["proposal_id"] == "prop_recovered"

        # Now try acquiring a second lock while the live PID holds it -> MUST block!
        lock2 = RealRepoApplyLock(locks_dir=locks_dir, repo_root=repo, timeout_seconds=0.1)
        with pytest.raises(ConcurrentApplyError, match="already locked"):
            lock2.acquire(proposal_id="prop_second")

        lock.release()
        assert not lock.lock_file.exists()

    def test_audit_bug_07_and_08_restart_recovery_and_exact_patch_idempotency(self, tmp_path: Path):
        """After restart (artifact missing from memory) + exact approved patch already on disk:
        - No Project.add_task AttributeError (AUDIT-BUG-07)
        - Idempotent recovery succeeds & consumes grant (AUDIT-BUG-08)
        - Subsequent replay is blocked by GrantReplayedError!
        """
        repo = tmp_path / "target_repo"
        head = _init_git_repo(repo)
        runs_dir = tmp_path / ".runs"
        runs_dir.mkdir()
        svc1 = CompanyService(output_dir=str(runs_dir))
        svc1.create_project("proj_rec", "Recovery Project")

        patch_text = (
            "diff --git a/app.py b/app.py\n"
            "--- a/app.py\n"
            "+++ b/app.py\n"
            "@@ -1,2 +1,2 @@\n"
            " def greet():\n"
            "-    return 'hello'\n"
            "+    return 'hello_stage2'\n"
        )
        patch_f = runs_dir / "code.patch"
        patch_f.write_text(patch_text, encoding="utf-8")
        qa_rep_f = runs_dir / "qa_rep.md"
        qa_rep_f.write_text("# QA Rep\n", encoding="utf-8")
        qa_exec_f = runs_dir / "qa_exec.md"
        qa_exec_f.write_text("# QA Exec\n", encoding="utf-8")

        t = svc1.create_task("proj_rec", "Code", "Update greet", required_roles=["developer"])
        r = t.create_run()
        patch_art = Artifact(
            id="art_patch_rec",
            run_id=r.id,
            name="code.patch",
            path="code.patch",
            artifact_type=ArtifactType.CODE_PATCH.value,
            producer_role="developer",
            sha256=hashlib.sha256(patch_f.read_bytes()).hexdigest(),
            durable=True,
            metadata={
                "base_commit_hash": head,
                "changed_files": ["app.py"],
                "verification_outcomes": [{"status": "PASS", "exit_code": 0}],
            },
        )
        qa_rep_art = Artifact(
            id="art_qarep_rec",
            run_id=r.id,
            name="qa_rep.md",
            path="qa_rep.md",
            artifact_type=ArtifactType.QA_REPORT.value,
            producer_role="qa",
            sha256=hashlib.sha256(qa_rep_f.read_bytes()).hexdigest(),
            durable=True,
            metadata={"code_patch_artifact_id": patch_art.id, "code_patch_sha256": patch_art.sha256},
        )
        qa_exec_art = Artifact(
            id="art_qaexec_rec",
            run_id=r.id,
            name="qa_exec.md",
            path="qa_exec.md",
            artifact_type=ArtifactType.QA_EXECUTION_REPORT.value,
            producer_role="qa",
            sha256=hashlib.sha256(qa_exec_f.read_bytes()).hexdigest(),
            durable=True,
            metadata={
                "code_patch_artifact_id": patch_art.id,
                "code_patch_sha256": patch_art.sha256,
                "qa_report_artifact_id": qa_rep_art.id,
                "verdict": "PASS",
                "final_verdict": "PASS",
                "verification_actions_executed": 1,
                "execution_outcomes": [{"status": "PASS", "exit_code": 0}],
            },
        )
        r.artifacts.extend([patch_art, qa_rep_art, qa_exec_art])
        r.complete(RunStatus.SUCCESS.value)
        t.complete(TaskStatus.COMPLETED.value, "done")

        prop = svc1.prepare_real_repo_apply(
            code_patch_artifact_id=patch_art.id,
            qa_execution_report_artifact_id=qa_exec_art.id,
            target_repo_root=repo,
            project_id="proj_rec",
        )
        grant = svc1.approve_real_repo_apply(
            proposal_id=prop.proposal_id,
            founder_approval_id="human_founder_ok_42",
            approver="Human Founder",
            project_id="proj_rec",
        )

        # Simulate crash AFTER git apply succeeded on disk, BEFORE grant consumption,
        # AND restart into a fresh CompanyService instance (no in-memory task/artifact!)
        (repo / "app.py").write_text("def greet():\n    return 'hello_stage2'\n", encoding="utf-8")

        svc2 = CompanyService(output_dir=str(runs_dir))
        svc2.create_project("proj_rec", "Recovery Project")

        res = svc2.execute_real_repo_apply(grant.grant_id, project_id="proj_rec")
        assert res.status == RealRepoApplyStatus.APPLIED_SUCCESSFULLY.value
        assert "Idempotently recovered" in res.summary
        assert f"task_apply_{grant.proposal_id}" in svc2.get_project("proj_rec").tasks

        # Replay MUST be denied even after idempotent recovery
        with pytest.raises(GrantReplayedError):
            svc2.execute_real_repo_apply(grant.grant_id, project_id="proj_rec")

    def test_tampered_same_file_classified_partial_and_fails_closed(self, tmp_path: Path):
        """If the same file is edited with DIFFERENT content than the approved diff, fail closed."""
        repo = tmp_path / "repo_tamper"
        _init_git_repo(repo)
        patch_text = (
            "diff --git a/app.py b/app.py\n"
            "--- a/app.py\n"
            "+++ b/app.py\n"
            "@@ -1,2 +1,2 @@\n"
            " def greet():\n"
            "-    return 'hello'\n"
            "+    return 'expected_change'\n"
        )
        # Tamper with app.py using different content
        (repo / "app.py").write_text("def greet():\n    return 'unexpected_tamper'\n", encoding="utf-8")
        state = classify_crash_state(repo, patch_text, expected_files=("app.py",))
        assert state == CrashStateClassification.PARTIAL_OR_UNKNOWN_STATE


# ==============================================================================
# DEF-025 (Windows Worktree Cleanup & kill_process_tree) & DEF-026 (Deprecation)
# ==============================================================================

class TestDEF025AndDEF026WorktreeAndDeprecation:

    def test_worktree_remove_retries_on_transient_windows_permission_error(self, tmp_path: Path):
        """WorktreeSession.remove succeeds cleanly even if initial git remove fails transiently."""
        repo = tmp_path / "wt_repo"
        head = _init_git_repo(repo)
        mgr = WorktreeManager(repo_root=repo, worktrees_dir=tmp_path / "wts")
        session = mgr.create_qa_worktree(base_commit_hash=head, session_id="wt_retry_test")
        assert session.worktree_path.exists()

        calls = {"n": 0}
        real_run_git = run_git

        def flaky_run_git(args, cwd, timeout=30.0):
            if args[:2] == ["worktree", "remove"] and calls["n"] < 2:
                calls["n"] += 1
                return 1, "", "error: failed to delete: Permission denied"
            return real_run_git(args, cwd, timeout=timeout)

        with patch("jester_ai_company.worktree.run_git", side_effect=flaky_run_git), patch(
            "jester_ai_company.worktree.time.sleep", return_value=None
        ):
            session.remove()

        assert session.is_cleaned_up is True
        assert not session.worktree_path.exists()
        assert calls["n"] == 2

    def test_kill_process_tree_handles_already_exited_process_cleanly(self):
        """kill_process_tree returns True on exit code 128 (already exited) without error."""
        fake_res = MagicMock(returncode=128)
        with patch("jester_ai_company.runtime.sys.platform", "win32"), patch(
            "jester_ai_company.runtime.subprocess.run", return_value=fake_res
        ):
            assert kill_process_tree(999999) is True

    def test_def_026_legacy_task_executor_emits_deprecation_warning(self, tmp_path: Path):
        """Legacy TaskExecutor.execute_task emits DeprecationWarning."""
        svc = CompanyService(output_dir=str(tmp_path / ".runs"))
        svc.create_project("proj_dep", "Dep")
        task = svc.create_task("proj_dep", "Legacy", "Dry run", required_roles=["developer"])
        executor = TaskExecutor(company=svc.company, output_dir=str(tmp_path / ".runs"))
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            executor.execute_task(task, dry_run=True)
        assert any(issubclass(w.category, DeprecationWarning) for w in caught)
