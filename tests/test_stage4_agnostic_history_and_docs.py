"""Stage 4 regression tests: Project-Agnosticism (DEF-023), Non-Destructive History (DEF-028),
and Tools/Docs/Telemetry Sync (DEF-029).
"""

import hashlib
import json
from pathlib import Path

from jester_ai_company.core import Task
from jester_ai_company.durable_storage import DurableRunStorage
from jester_ai_company.orchestrator import CompanyObjective, CompanyRun, CompanyRunState
from jester_ai_company.prototype_renderer import (
    ensure_authorized_brand_assets,
    generate_svg_preview,
)
from jester_ai_company.status import get_pipeline_telemetry
from jester_ai_company.ux_result import build_ux_execution_prompt
from tools.verify_company import verify_company


def test_ux_prompt_is_project_agnostic_for_generic_projects() -> None:
    task = Task(
        id="t_acme_ux",
        project_id="prj_acme",
        title="[UX] Redesign billing dashboard visual concepts",
        goal="Design 3 visual prototype concepts for Acme Cloud billing dashboard",
        constraints=["Responsive desktop and mobile"],
        expected_output=["UX_SPEC", "concepts"],
    )
    prompt = build_ux_execution_prompt(task)
    assert "JESTER (Social Astrology" not in prompt
    assert "#FF7A2F" not in prompt
    assert "jester_logo.svg" not in prompt
    assert "100% Georgian-first" not in prompt
    assert "VISUAL PROTOTYPING REQUIREMENTS:" in prompt


def test_ux_prompt_supports_custom_brand_config() -> None:
    task = Task(
        id="t_custom_ux",
        project_id="prj_nova",
        title="[UX] Onboarding prototype",
        goal="Create visual prototype for Nova Analytics onboarding",
        constraints=[],
        expected_output=["concepts"],
    )
    prompt = build_ux_execution_prompt(
        task,
        brand_config={
            "project_id": "prj_nova",
            "brand_name": "Nova Analytics",
            "design_tokens": {"primary_color": "#0EA5E9", "canvas_color": "#0F172A"},
            "language": "en",
        },
    )
    assert "Nova Analytics" in prompt
    assert "#0EA5E9" in prompt
    assert "jester_logo.svg" not in prompt


def test_prototype_renderer_is_project_agnostic(tmp_path: Path) -> None:
    ensure_authorized_brand_assets(tmp_path, project_id="prj_acme")
    assert not (tmp_path / "jester_logo.svg").exists()

    meta = {
        "title": "Acme Billing",
        "heading": "Usage & Invoices",
        "subheading": "Real-time cloud spend",
        "buttons": ["Upgrade Plan"],
        "inputs": ["Workspace ID"],
        "bg_color": "#F8FAFC",
    }
    svg_desktop = generate_svg_preview(meta, "concept_1", 1280, 800, is_mobile=False)
    svg_mobile = generate_svg_preview(meta, "concept_1", 390, 844, is_mobile=True)

    for svg in (svg_desktop, svg_mobile):
        assert "jester.app" not in svg
        assert "Relationship Intelligence" not in svg
        assert "Authentic Connections" not in svg
        assert "#FF7A2F" not in svg
        assert "Acme Billing" in svg or "Usage &amp; Invoices" in svg or "Usage & Invoices" in svg


def test_durable_storage_non_destructive_health_reconcile_and_archive(tmp_path: Path) -> None:
    storage_root = tmp_path / ".runs"
    storage = DurableRunStorage(storage_root)

    # 1. Create one stale RUNNING run and one terminal COMPLETED run
    stale_run = CompanyRun(
        run_id="crun_stale_01",
        objective=CompanyObjective(id="obj_1", title="Stale", description="Interrupted run"),
        state=CompanyRunState.RUNNING.value,
    )
    done_run = CompanyRun(
        run_id="crun_done_01",
        objective=CompanyObjective(id="obj_2", title="Done", description="Completed run"),
        state=CompanyRunState.COMPLETED.value,
    )
    storage.save_company_run(stale_run)
    storage.save_company_run(done_run)

    health = storage.inspect_storage_health()
    assert health["total_company_runs"] == 2
    assert health["stale_run_ids"] == ["crun_stale_01"]
    assert health["non_destructive"] is True

    # 2. Startup reconciliation marks stale run INTERRUPTED via append-only event
    reconciled = storage.reconcile_stale_runs_on_startup()
    assert reconciled == ["crun_stale_01"]

    reloaded_stale = storage.load_company_run("crun_stale_01")
    assert reloaded_stale.state == CompanyRunState.INTERRUPTED.value
    assert any(e.get("event_type") == "STALE_RUN_DETECTED_ON_STARTUP" for e in reloaded_stale.events)

    # 3. Record original SHA-256s in .runs/ before archiving
    orig_done_manifest = (storage.runs_dir / "crun_done_01" / "run_manifest.json").read_bytes()
    orig_done_sha = hashlib.sha256(orig_done_manifest).hexdigest()

    archive_dir = tmp_path / ".runs_archive" / "snap_01"
    summary = storage.archive_completed_runs(archive_root=archive_dir)
    assert summary["originals_preserved"] is True
    assert summary["archived_run_count"] == 2  # both COMPLETED and INTERRUPTED are terminal

    archived_manifest = archive_dir / "crun_done_01" / "run_manifest.json"
    assert archived_manifest.is_file()
    assert hashlib.sha256(archived_manifest.read_bytes()).hexdigest() == orig_done_sha

    # Verify original .runs/ files remain 100% untouched
    assert (storage.runs_dir / "crun_done_01" / "run_manifest.json").read_bytes() == orig_done_manifest
    manifest_json = json.loads((archive_dir / "archive_manifest.json").read_text(encoding="utf-8"))
    assert manifest_json["originals_preserved"] is True


def test_verify_company_and_status_telemetry(tmp_path: Path) -> None:
    assert verify_company() is True

    runs_root = tmp_path / ".runs"
    storage = DurableRunStorage(runs_root)
    storage.save_company_run(
        CompanyRun(
            run_id="crun_tel_01",
            objective=CompanyObjective(id="obj_t", title="Tel", description="Telemetry check"),
            state=CompanyRunState.COMPLETED.value,
        )
    )
    tel = get_pipeline_telemetry(repo_root=tmp_path)
    assert tel["company_runs_count"] == 1
    assert tel["company_run_states"]["COMPLETED"] == 1
    assert tel["latest_company_run"]["run_id"] == "crun_tel_01"
