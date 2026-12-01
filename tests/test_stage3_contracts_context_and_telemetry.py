"""Stage 3 Regression, Prompt-Contract, Context, Honesty & Telemetry Tests.

Covers all Stage 3 defects from docs/audit/REMEDIATION_PLAN_V2.md:
- DEF-012 (AUDIT-BUG-09A, AUDIT-BUG-09B): All 7 agent.md contracts synced with Python enums/parsers
- DEF-013 (AUDIT-BUG-12): Honest CEO decision_source (MODEL | HEURISTIC | FALLBACK), real file investigation, configurable is_production
- DEF-018 (AUDIT-BUG-11): Zero silent 28k truncation; 35k prompt preserves tail JSON schema via stdin; oversized fails closed
- DEF-019: ContextEnvelope & role_knowledge delivered to research, marketing, qa & CEO prompts; max_sources strictly enforced
- DEF-022 (AUDIT-BUG-10): Engineering pipeline & CEO planning record real task_id & measured durations (no qa_exec_art.task_id crash)
"""

import hashlib
import json
from pathlib import Path
import re
import time
from unittest.mock import MagicMock, patch

import pytest

from jester_ai_company.ceo_contract import (
    CEODecisionResult,
    TaskCategory,
    build_ceo_evaluation_prompt,
    build_ceo_team_selection_prompt,
    parse_and_validate_ceo_decision,
    parse_and_validate_team_selection,
)
from jester_ai_company.context import CompanyObjective
from jester_ai_company.control_center import create_server
from jester_ai_company.core import Artifact, ArtifactType, RunStatus, TaskStatus
from jester_ai_company.developer_mutation import parse_and_validate_developer_mutation_result
from jester_ai_company.developer_result import parse_and_validate_developer_result
from jester_ai_company.execution_grant import VerificationAction
from jester_ai_company.knowledge import (
    ProjectContextExcerpt,
    ProjectKnowledgeCatalog,
    ProjectKnowledgeManifest,
    ProjectKnowledgeSource,
    RoleKnowledgePolicy,
    SourceAuthority,
)
from jester_ai_company.marketing_result import parse_and_validate_marketing_result
from jester_ai_company.orchestrator import (
    CEOOrchestrationPlan,
    CEOPlannedWorkItem,
    CompanyRunState,
    SUPPORTED_QA_CAPABILITIES,
    WorkItemState,
)
from jester_ai_company.product_result import parse_and_validate_product_result
from jester_ai_company.project import RepositoryPolicy
from jester_ai_company.qa_execution import (
    QAActionAuthorizationDecision,
    QAExecutionActionAudit,
    parse_and_validate_qa_verdict,
)
from jester_ai_company.qa_result import (
    parse_and_validate_qa_planning_result,
    parse_and_validate_qa_result,
)
from jester_ai_company.repair import parse_and_validate_developer_repair_plan
from jester_ai_company.research_result import parse_and_validate_research_result
from jester_ai_company.runtime import (
    AgentExecutionResult,
    AntigravityRuntime,
    MAX_CLI_ARG_PROMPT_LEN,
    MAX_TOTAL_PROMPT_LEN,
    PromptBudgetExceededError,
)
from jester_ai_company.service import CompanyService
from jester_ai_company.telemetry import RunExecutionTelemetry
from jester_ai_company.ux_result import parse_and_validate_ux_result
from jester_ai_company.verification import VerificationExecutionResult, VerificationStatus


REPO_ROOT = Path(__file__).resolve().parent.parent
AGENTS_DIR = REPO_ROOT / ".agents" / "agents"


def _extract_json_blocks(md_text: str) -> list[str]:
    return re.findall(r"```json\r?\n(.*?)\r?\n```", md_text, flags=re.DOTALL)


# ==============================================================================
# DEF-012 (AUDIT-BUG-09A, AUDIT-BUG-09B): All 7 agent.md Contracts Synced
# ==============================================================================

class TestDEF012AgentPromptContracts:

    def test_audit_bug_09a_ceo_and_qa_capabilities_match_python_enum(self):
        """Neither ceo/agent.md nor qa/agent.md may advertise unsupported capability 'audit'."""
        for role in ("ceo", "qa"):
            text = (AGENTS_DIR / role / "agent.md").read_text(encoding="utf-8")
            assert "`audit`" not in text, f"{role}/agent.md still advertises invalid capability `audit`!"
            for cap in SUPPORTED_QA_CAPABILITIES:
                assert f"`{cap}`" in text, f"{role}/agent.md missing supported QA capability `{cap}`!"

    def test_audit_bug_09b_ceo_task_categories_exact_match_python_enum(self):
        """Every task_category listed in ceo/agent.md MUST be valid in TaskCategory enum."""
        ceo_text = (AGENTS_DIR / "ceo" / "agent.md").read_text(encoding="utf-8")
        match = re.search(r"- `task_category`:([^\n]+)", ceo_text)
        assert match is not None, "Could not locate task_category enum line in ceo/agent.md"
        listed_cats = set(re.findall(r'"([A-Z_]+)"', match.group(1)))
        valid_cats = {c.value for c in TaskCategory}
        assert listed_cats == valid_cats, f"ceo/agent.md task_category mismatch: {listed_cats} != {valid_cats}"

    def test_all_seven_agent_md_json_examples_parse_with_runtime_validators(self):
        """All 7 agent.md structured JSON examples must parse cleanly with actual Python parsers."""
        # 1. CEO
        ceo_blocks = _extract_json_blocks((AGENTS_DIR / "ceo" / "agent.md").read_text(encoding="utf-8"))
        assert len(ceo_blocks) >= 2
        parse_and_validate_ceo_decision(ceo_blocks[0])
        parse_and_validate_team_selection(ceo_blocks[1])

        # 2. Product
        prod_blocks = _extract_json_blocks((AGENTS_DIR / "product" / "agent.md").read_text(encoding="utf-8"))
        assert len(prod_blocks) >= 1
        parse_and_validate_product_result(prod_blocks[0])

        # 3. Research
        res_blocks = _extract_json_blocks((AGENTS_DIR / "research" / "agent.md").read_text(encoding="utf-8"))
        assert len(res_blocks) >= 1
        parse_and_validate_research_result(res_blocks[0])

        # 4. UX (including visual prototyping concepts documentation)
        ux_text = (AGENTS_DIR / "ux" / "agent.md").read_text(encoding="utf-8")
        assert "concepts" in ux_text and "Founder Design Approval" in ux_text
        ux_blocks = _extract_json_blocks(ux_text)
        assert len(ux_blocks) >= 1
        parse_and_validate_ux_result(ux_blocks[0])

        # 5. Marketing
        mkt_blocks = _extract_json_blocks((AGENTS_DIR / "marketing" / "agent.md").read_text(encoding="utf-8"))
        assert len(mkt_blocks) >= 1
        parse_and_validate_marketing_result(mkt_blocks[0])

        # 6. Developer (Modes A, B, AND C Repair Planning!)
        dev_blocks = _extract_json_blocks((AGENTS_DIR / "developer" / "agent.md").read_text(encoding="utf-8"))
        assert len(dev_blocks) >= 3, "developer/agent.md must include Mode A, Mode B, and Mode C JSON examples"
        dev_plan = parse_and_validate_developer_result(dev_blocks[0])
        assert len(dev_plan.verification_actions) >= 1
        parse_and_validate_developer_mutation_result(dev_blocks[1])
        repair_plan = parse_and_validate_developer_repair_plan(dev_blocks[2])
        assert repair_plan.repair_id == "repair_iter_1"

        # 7. QA
        qa_blocks = _extract_json_blocks((AGENTS_DIR / "qa" / "agent.md").read_text(encoding="utf-8"))
        assert len(qa_blocks) >= 2
        parse_and_validate_qa_planning_result(qa_blocks[0])
        parse_and_validate_qa_result(qa_blocks[0])
        act = VerificationAction(action_type="pytest", target="tests/test_feature.py")
        audit = QAExecutionActionAudit(
            action_type="pytest",
            target="tests/test_feature.py",
            purpose="verify",
            decision=QAActionAuthorizationDecision.AUTHORIZED.value,
            reason="ok",
        )
        v_res = VerificationExecutionResult(
            action=act,
            status=VerificationStatus.PASS.value,
            exit_code=0,
            stdout="1 passed",
            stderr="",
            duration_ms=5.0,
        )
        parse_and_validate_qa_verdict(qa_blocks[1], [audit], [v_res])


# ==============================================================================
# DEF-018 (AUDIT-BUG-11): Zero Silent 28k Truncation + Fail-Closed Hard Limit
# ==============================================================================

class TestDEF018RuntimePromptDelivery:

    @patch("subprocess.Popen")
    def test_audit_bug_11_35000_char_prompt_preserves_tail_json_schema_via_stdin(self, mock_popen):
        """A 35,000-char prompt must NOT lose its trailing JSON schema — delivered intact via stdin."""
        rt = AntigravityRuntime()
        tail_schema = '\nSTRICT OUTPUT SCHEMA:\n{"schema_version": "1.0", "sentinel_tail_marker": "PRESERVED_100"}'
        big_prompt = ("A" * 35000) + tail_schema

        mock_proc = MagicMock()
        mock_proc.returncode = 0
        mock_proc.pid = 4242
        mock_proc.communicate.return_value = ("ok", "")
        mock_popen.return_value = mock_proc

        res = rt.execute(agent="ceo", prompt=big_prompt, timeout=30.0)
        assert res.success is True

        # Command uses --input-format stream-json --output-format stream-json (no truncated -p arg)
        cmd_passed = mock_popen.call_args.args[0]
        assert "--input-format" in cmd_passed
        assert "stream-json" in cmd_passed
        assert "--output-format" in cmd_passed
        assert "-p" not in cmd_passed
        assert mock_popen.call_args.kwargs.get("stdin") is not None

        # Full prompt with tail JSON schema delivered intact via NDJSON stdin!
        sent_input = mock_proc.communicate.call_args.kwargs.get("input")
        sent_envelope = json.loads(sent_input.strip())
        assert sent_envelope["event"] == "user"
        assert sent_envelope["message"]["content"] == big_prompt
        assert "PRESERVED_100" in sent_envelope["message"]["content"]
        assert len(sent_envelope["message"]["content"]) == len(big_prompt)

    def test_oversized_prompt_fails_closed_without_silent_truncation(self):
        """build_command(use_stdin=False) > 28k and execute() > MAX_TOTAL_PROMPT_LEN fail closed."""
        rt = AntigravityRuntime()
        with pytest.raises(PromptBudgetExceededError):
            rt.build_command(agent="ceo", prompt="X" * (MAX_CLI_ARG_PROMPT_LEN + 500), use_stdin=False)

        with pytest.raises(PromptBudgetExceededError):
            rt.execute(agent="ceo", prompt="Y" * (MAX_TOTAL_PROMPT_LEN + 10))


# ==============================================================================
# DEF-013 (AUDIT-BUG-12): Honest CEO decision_source & Real Investigation
# ==============================================================================

class TestDEF013HonestCEOTelemetryAndInvestigation:

    def test_audit_bug_12_non_production_reports_heuristic_never_model(self, tmp_path: Path):
        """With is_production=False, CEO team selection MUST report HEURISTIC, never MODEL."""
        svc = CompanyService(output_dir=str(tmp_path / ".runs"), is_production=False)
        obj = CompanyObjective(
            id="obj_honest",
            title="Fix null check in auth helper",
            description="Fix bug in backend/app/auth.py with unit test",
            acceptance_criteria=["Unit test passes"],
        )
        run = svc.create_company_run(obj)
        plan_json = json.dumps({
            "schema_version": "1.0",
            "plan_id": "plan_honest",
            "objective_id": "obj_honest",
            "version": 1,
            "work_items": [
                {"work_item_id": "wi_dev", "role": "developer", "objective": "Fix bug", "depends_on": []}
            ],
            "completion_criteria": ["Unit test passes"],
            "constraints": [],
        })
        runtime_calls = []

        def fake_exec(**kwargs):
            runtime_calls.append(kwargs.get("agent"))
            return AgentExecutionResult(agent="ceo", success=True, stdout=plan_json, stderr="", exit_code=0, duration_ms=12.0)

        with patch.object(svc.runtime, "execute", side_effect=fake_exec):
            planned = svc.plan_company_run(run.run_id)

        # Only propose_initial_company_plan invoked the model (1 call)
        assert len(runtime_calls) == 1
        assert planned.last_ceo_decision["decision_source"] == "HEURISTIC"
        assert planned.team_selection["decision_source"] == "HEURISTIC"
        team_evt = next(e for e in planned.events if e["event_type"] == "CEO_TEAM_SELECTED")
        assert team_evt["details"]["source"] == "HEURISTIC"
        assert team_evt["details"]["decision_source"] == "HEURISTIC"
        assert planned.execution_telemetry["decision_source"] == "HEURISTIC"
        assert planned.execution_telemetry["total_model_invocations"] == 1

    def test_production_mode_fallback_reports_fallback_never_model(self, tmp_path: Path):
        """When is_production=True and CEO model fails, decision_source MUST be FALLBACK."""
        svc = CompanyService(output_dir=str(tmp_path / ".runs"), is_production=True)
        obj = CompanyObjective(
            id="obj_fb",
            title="Fix bug in parser",
            description="Fix parser edge case",
            acceptance_criteria=["Parser handles empty input"],
        )
        run = svc.create_company_run(obj)

        with patch.object(
            svc.runtime,
            "execute",
            return_value=AgentExecutionResult(agent="ceo", success=False, stdout="", stderr="503 unavailable", exit_code=1, duration_ms=5.0),
        ):
            decision = svc.evaluate_company_objective(run)
            team = svc.select_company_team(run)

        assert decision.decision_source == "FALLBACK"
        assert decision.fallback_reason is not None
        assert team.decision_source == "FALLBACK"
        assert team.fallback_activated is True

    def test_investigate_objective_reads_real_file_excerpts_and_skips_secrets(self, tmp_path: Path):
        """investigate_objective reads bounded excerpts from target repo files and skips .env."""
        repo = tmp_path / "target"
        (repo / "src").mkdir(parents=True)
        (repo / "src" / "billing.py").write_text("# Billing module\ndef charge(amount):\n    return amount\n", encoding="utf-8")
        (repo / ".env").write_text("SECRET_KEY=DO_NOT_LEAK_12345\n", encoding="utf-8")

        svc = CompanyService(output_dir=str(tmp_path / ".runs"))
        obj = CompanyObjective(
            id="obj_inv",
            title="Check billing",
            description="Inspect billing implementation",
            target_repository=str(repo),
        )
        run = svc.create_company_run(obj)
        dec = CEODecisionResult(
            decision="INVESTIGATE",
            reasoning_summary="Inspect billing module",
            investigation_targets=["src/billing.py", ".env"],
        )
        findings = svc.investigate_objective(run.run_id, dec)
        joined = "\n".join(findings)
        assert "def charge(amount):" in joined
        assert "DO_NOT_LEAK_12345" not in joined
        assert "Skipped protected file: .env" in joined

    def test_control_center_create_server_respects_is_production_flag(self, tmp_path: Path):
        svc_dir = tmp_path / ".runs"
        srv = create_server(host="127.0.0.1", port=0, load_history=False, is_production=True)
        try:
            assert srv.RequestHandlerClass.service.is_production is True
        finally:
            srv.server_close()


# ==============================================================================
# DEF-019: Context Delivery to All Roles & Strict max_sources Enforcement
# ==============================================================================

class TestDEF019ContextDeliveryAndMaxSources:

    def test_max_sources_strictly_enforced_even_with_excess_mandatory_ids(self, tmp_path: Path):
        """select_sources_for_role MUST NEVER return more than policy.max_sources."""
        (tmp_path / "docs").mkdir(parents=True, exist_ok=True)
        for i in range(6):
            (tmp_path / "docs" / f"doc_{i}.md").write_text(f"# Doc {i}\n", encoding="utf-8")
        sources = tuple(
            ProjectKnowledgeSource(
                source_id=f"src_{i}",
                relative_path=f"docs/doc_{i}.md",
                domain="product",
                authority=SourceAuthority.AUTHORITATIVE,
                description=f"Doc {i}",
                safe_for_context=True,
            )
            for i in range(6)
        )
        manifest = ProjectKnowledgeManifest(
            project_id="prj_k",
            repository_id="repo_k",
            sources=sources,
        )
        policy_repo = RepositoryPolicy(read_allowed=("docs/**",), mutation_allowed=(), denied=())
        catalog = ProjectKnowledgeCatalog(manifest=manifest, repo_root=tmp_path, repo_policy=policy_repo)

        role_policy = RoleKnowledgePolicy(
            role="product",
            primary_domains=("product",),
            mandatory_source_ids=tuple(f"src_{i}" for i in range(6)),
            max_sources=3,
        )
        selected = catalog.select_sources_for_role(role_policy)
        assert len(selected) == 3

    def test_ceo_evaluation_and_team_selection_prompts_include_project_knowledge(self):
        """CEO prompts must render supplied project_knowledge excerpts."""
        excerpt = ProjectContextExcerpt(
            source_id="src_arch",
            relative_path="docs/ARCH.md",
            domain="architecture",
            authority=SourceAuthority.AUTHORITATIVE.value,
            truth_scope="specification",
            content="CANONICAL_ARCH_SENTINEL_XYZ",
            content_sha256="a" * 64,
            repository_revision="abc123",
            character_count=27,
        )
        obj = CompanyObjective(id="obj_k", title="Add caching", description="Add Redis cache")
        eval_prompt = build_ceo_evaluation_prompt(obj, project_knowledge=[excerpt])
        team_prompt = build_ceo_team_selection_prompt(obj, project_knowledge=[excerpt])
        assert "CANONICAL_ARCH_SENTINEL_XYZ" in eval_prompt
        assert "CANONICAL_ARCH_SENTINEL_XYZ" in team_prompt

    def test_research_marketing_qa_receive_project_knowledge_in_prompts(self, tmp_path: Path):
        """Research, Marketing, and QA planning tasks must include provided project_knowledge in prompts."""
        svc = CompanyService(output_dir=str(tmp_path / ".runs"))
        svc.create_project("prj_ctx", "Context Project")
        excerpt = ProjectContextExcerpt(
            source_id="src_brand",
            relative_path="docs/BRAND.md",
            domain="brand",
            authority=SourceAuthority.AUTHORITATIVE.value,
            truth_scope="specification",
            content="UNIQUE_KNOWLEDGE_SENTINEL_9876",
            content_sha256="b" * 64,
            repository_revision="HEAD",
            character_count=30,
        )

        captured_prompts: dict[str, str] = {}

        def fake_specialist_exec(task, agent_name, prompt, result_parser, **kwargs):
            captured_prompts[agent_name] = prompt
            r = task.create_run()
            r.complete(RunStatus.SUCCESS.value)
            task.complete(TaskStatus.COMPLETED.value, "ok")
            return r

        with patch.object(svc, "_execute_specialist_task", side_effect=fake_specialist_exec):
            t_res = svc.create_task("prj_ctx", "R", "Research", required_roles=["research"])
            svc.execute_research_task(t_res.id, project_id="prj_ctx", project_knowledge=[excerpt])

            t_mkt = svc.create_task("prj_ctx", "M", "Marketing", required_roles=["marketing"])
            svc.execute_marketing_task(t_mkt.id, project_id="prj_ctx", project_knowledge=[excerpt])

            t_qa = svc.create_task("prj_ctx", "Q", "QA Plan", required_roles=["qa"])
            svc.execute_qa_planning_task(t_qa.id, project_id="prj_ctx", capability="test_strategy", project_knowledge=[excerpt])

        for role in ("research", "marketing", "qa"):
            assert role in captured_prompts
            assert "UNIQUE_KNOWLEDGE_SENTINEL_9876" in captured_prompts[role], f"Role '{role}' did not receive project_knowledge!"


# ==============================================================================
# DEF-022 (AUDIT-BUG-10): Real Telemetry (No qa_exec_art.task_id Crash / Fake Latencies)
# ==============================================================================

class TestDEF022RealTelemetry:

    def test_audit_bug_10_engineering_pipeline_records_qa_telemetry_with_real_task_id(self):
        """Verify engineering_pipeline.py no longer references nonexistent qa_exec_art.task_id or hardcoded 0.15/0.1."""
        src = (REPO_ROOT / "jester_ai_company" / "engineering_pipeline.py").read_text(encoding="utf-8")
        assert "qa_exec_art.task_id" not in src
        assert "duration_seconds=0.15" not in src
        assert "duration_seconds=0.1," not in src
        assert "task_id=qa_verify_task_id" in src
        assert "dev_elapsed_seconds" in src and "qa_elapsed_seconds" in src

    def test_ceo_planning_records_measured_wall_clock_duration_not_hardcoded_005(self, tmp_path: Path):
        """plan_company_run measures real duration via time.perf_counter instead of hardcoded 0.05."""
        svc = CompanyService(output_dir=str(tmp_path / ".runs"), is_production=False)
        obj = CompanyObjective(
            id="obj_tel",
            title="Fix typo in docs",
            description="Fix typo in README.md",
            acceptance_criteria=["Typo fixed"],
        )
        run = svc.create_company_run(obj)
        plan_json = json.dumps({
            "schema_version": "1.0",
            "plan_id": "plan_tel",
            "objective_id": "obj_tel",
            "version": 1,
            "work_items": [
                {"work_item_id": "wi_dev", "role": "developer", "objective": "Fix typo", "depends_on": []}
            ],
            "completion_criteria": ["Typo fixed"],
            "constraints": [],
        })

        def slow_ceo(**kwargs):
            time.sleep(0.12)
            return AgentExecutionResult(agent="ceo", success=True, stdout=plan_json, stderr="", exit_code=0, duration_ms=120.0)

        with patch.object(svc.runtime, "execute", side_effect=slow_ceo):
            planned = svc.plan_company_run(run.run_id)

        ceo_entries = [s for s in planned.execution_telemetry.get("specialist_metrics", []) if s.get("role") == "ceo"]
        assert len(ceo_entries) == 1
        assert ceo_entries[0]["duration_seconds"] >= 0.1
        assert ceo_entries[0]["duration_seconds"] != 0.05
