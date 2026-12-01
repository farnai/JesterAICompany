"""Tests for Phase 1 Lean Mode, Toggleable Specialist Roster, and Direct Dispatch."""

from __future__ import annotations

import json
from pathlib import Path
import threading
import urllib.error
import urllib.request

import pytest

from jester_ai_company.control_center import AUTH_HEADER_NAME, create_server
from jester_ai_company.orchestrator import CompanyObjective, CompanyRunState
from jester_ai_company.service import CompanyService


def test_lean_mode_default_roster_and_toggling(tmp_path: Path) -> None:
    svc = CompanyService(output_dir=str(tmp_path / "runs"), lean_mode=True)
    cfg = svc.get_roster_config()
    assert cfg["lean_mode"] is True
    assert cfg["enabled_roles"] == ["developer", "ux", "qa"]
    assert set(cfg["all_roles"]) == {"product", "ux", "developer", "qa", "research", "marketing"}

    updated = svc.set_roster_config(enabled_roles=["developer", "ux"])
    assert updated["enabled_roles"] == ["developer", "ux"]

    # Empty roster must fail closed
    with pytest.raises(ValueError, match="At least one specialist role must remain enabled"):
        svc.set_roster_config(enabled_roles=[])


def test_lean_mode_direct_dispatch_developer_without_product_or_ux(tmp_path: Path) -> None:
    svc = CompanyService(output_dir=str(tmp_path / "runs"), lean_mode=True)

    obj = CompanyObjective(
        id="obj_direct_dev",
        title="Add clamping helper in math_utils.py",
        description="Implement clamp_score(v) returning min(100, max(0, v)) with unit test.",
        required_roles=["developer"],
    )
    run = svc.create_company_run(objective=obj)
    planned = svc.plan_company_run(run.run_id)

    assert planned.state == CompanyRunState.PLAN_READY.value
    assert planned.active_plan is not None
    assert planned.active_plan.allow_direct_developer is True
    assert [w.role for w in planned.active_plan.work_items] == ["developer"]
    assert planned.team_selection is not None
    assert planned.team_selection["decision_source"] == "DIRECT_DISPATCH"

    started = svc.start_company_run(run.run_id)
    assert started.state == CompanyRunState.RUNNING.value


def test_lean_mode_direct_dispatch_ux_and_developer_chain(tmp_path: Path) -> None:
    svc = CompanyService(output_dir=str(tmp_path / "runs"), lean_mode=True)

    obj = CompanyObjective(
        id="obj_ux_dev",
        title="Redesign header button spacing",
        description="Create UX layout spec and implement CSS spacing fix.",
        required_roles=["developer", "ux"],
    )
    run = svc.create_company_run(objective=obj)
    planned = svc.plan_company_run(run.run_id)

    assert planned.state == CompanyRunState.PLAN_READY.value
    assert planned.active_plan is not None
    assert [w.role for w in planned.active_plan.work_items] == ["ux", "developer"]
    dev_item = planned.active_plan.work_items[1]
    assert dev_item.depends_on == ["wi_ux"]


def test_lean_mode_auto_respects_enabled_roster_and_never_pauses_for_clarification(tmp_path: Path) -> None:
    svc = CompanyService(output_dir=str(tmp_path / "runs"), lean_mode=True)
    # Disable UX too so only Developer + QA remain active
    svc.set_roster_config(enabled_roles=["developer", "qa"])

    # Even with a terse prompt and zero acceptance criteria, Lean Mode never pauses in WAITING_FOR_CLARIFICATION
    obj = CompanyObjective(
        id="obj_terse",
        title="Fix login button alignment",
        description="Fix login button alignment",
    )
    run = svc.create_company_run(objective=obj)
    planned = svc.plan_company_run(run.run_id)

    assert planned.state == CompanyRunState.PLAN_READY.value
    assert planned.active_plan is not None
    assert [w.role for w in planned.active_plan.work_items] == ["developer"]


def test_control_center_roster_and_direct_dispatch_endpoints(tmp_path: Path) -> None:
    svc = CompanyService(output_dir=str(tmp_path / "runs"), lean_mode=True)
    server = create_server(host="127.0.0.1", port=0, service=svc)
    port = server.server_address[1]
    token = server.RequestHandlerClass.auth_token  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        base_url = f"http://127.0.0.1:{port}"
        headers = {
            AUTH_HEADER_NAME: token,
            "Content-Type": "application/json",
        }

        # 1. GET /api/roster
        req_get = urllib.request.Request(f"{base_url}/api/roster", headers=headers)
        with urllib.request.urlopen(req_get, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        assert data["lean_mode"] is True
        assert data["enabled_roles"] == ["developer", "ux", "qa"]

        # 2. POST /api/roster to toggle roles
        req_post = urllib.request.Request(
            f"{base_url}/api/roster",
            data=json.dumps({"enabled_roles": ["developer", "ux", "product"]}).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req_post, timeout=5) as resp2:
            data2 = json.loads(resp2.read().decode("utf-8"))
        assert data2["enabled_roles"] == ["developer", "ux", "product"]

        # 3. POST /api/company-runs with required_roles and auto_run=False
        req_run = urllib.request.Request(
            f"{base_url}/api/company-runs",
            data=json.dumps({
                "title": "Quick Developer Patch",
                "description": "Add helper function",
                "required_roles": ["developer"],
                "auto_run": False,
            }).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req_run, timeout=5) as resp3:
            run_payload = json.loads(resp3.read().decode("utf-8"))
        assert run_payload["objective"]["required_roles"] == ["developer"]
    finally:
        server.shutdown()
        server.server_close()
