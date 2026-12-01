"""Tests for Control Center Model Selector & AntigravityRuntime --model support."""

from __future__ import annotations

import json
from pathlib import Path
import threading
import urllib.error
import urllib.request
from unittest.mock import patch

import pytest

from jester_ai_company.control_center import AUTH_HEADER_NAME, create_server
from jester_ai_company.runtime import (
    AntigravityRuntime,
    InvalidAgentError,
    parse_agy_models_output,
    validate_model_id,
)
from jester_ai_company.service import CompanyService


def test_validate_model_id_and_parse_output() -> None:
    assert validate_model_id(None) is None
    assert validate_model_id("") is None
    assert validate_model_id("   ") is None
    assert validate_model_id("gemini-4-neon-high") == "gemini-4-neon-high"
    assert validate_model_id("claude-sonnet-5-5-high") == "claude-sonnet-5-5-high"

    for bad in ("--dangerously-skip-permissions", "model; rm -rf", "bad model", "-x"):
        with pytest.raises(ValueError):
            validate_model_id(bad)

    raw = (
        "Fetching available models...\n"
        "gemini-4-neon-high\tGemini 4 Neon (High)\n"
        "claude-sonnet-5-5-high\tClaude Sonnet 5.5 (High)\n"
        "gemini-4-neon-high\tDuplicate Ignored\n"
    )
    parsed = parse_agy_models_output(raw)
    assert parsed == [
        {"id": "gemini-4-neon-high", "label": "Gemini 4 Neon (High)"},
        {"id": "claude-sonnet-5-5-high", "label": "Claude Sonnet 5.5 (High)"},
    ]


def test_runtime_build_command_model_overrides() -> None:
    rt = AntigravityRuntime()
    cmd_auto = rt.build_command("ceo", "Hello")
    assert "--model" not in cmd_auto

    rt.set_default_model("gemini-4-carbon-low")
    cmd_default = rt.build_command("ceo", "Hello")
    assert "--model" in cmd_default
    assert cmd_default[cmd_default.index("--model") + 1] == "gemini-4-carbon-low"

    rt.set_role_model("developer", "claude-sonnet-5-5-high")
    cmd_dev = rt.build_command("developer", "Implement", use_stdin=True)
    assert cmd_dev[cmd_dev.index("--model") + 1] == "claude-sonnet-5-5-high"
    assert "--input-format" in cmd_dev

    # Clearing role override reverts to default_model
    rt.set_role_model("developer", "")
    cmd_dev2 = rt.build_command("developer", "Implement")
    assert cmd_dev2[cmd_dev2.index("--model") + 1] == "gemini-4-carbon-low"

    # Unknown role rejected
    with pytest.raises(InvalidAgentError):
        rt.set_role_model("unknown_role", "gemini-4-neon-high")


def test_control_center_models_endpoints(tmp_path: Path) -> None:
    service = CompanyService(output_dir=str(tmp_path / "runs"))
    server = create_server(host="127.0.0.1", port=0, service=service)
    port = server.server_address[1]
    token = server.RequestHandlerClass.auth_token  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    mock_models = [
        {"id": "gemini-4-neon-high", "label": "Gemini 4 Neon (High)"},
        {"id": "gemini-4-carbon-low", "label": "Gemini 4 Carbon (Low)"},
    ]

    try:
        base_url = f"http://127.0.0.1:{port}"

        # Unauthenticated GET /api/models must fail closed with 401
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(f"{base_url}/api/models")
        assert exc_info.value.code == 401

        with patch("jester_ai_company.control_center.list_available_agy_models", return_value=mock_models):
            # Authenticated GET /api/models
            req = urllib.request.Request(
                f"{base_url}/api/models",
                headers={AUTH_HEADER_NAME: token},
            )
            with urllib.request.urlopen(req) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            assert data["models"] == mock_models
            assert data["default_model"] == ""
            assert data["role_models"] == {}

            # Authenticated POST /api/models updates global + per-role overrides
            body = json.dumps({
                "default_model": "gemini-4-carbon-low",
                "role_models": {"developer": "gemini-4-neon-high"},
            }).encode("utf-8")
            post_req = urllib.request.Request(
                f"{base_url}/api/models",
                data=body,
                method="POST",
                headers={
                    "Content-Type": "application/json",
                    AUTH_HEADER_NAME: token,
                },
            )
            with urllib.request.urlopen(post_req) as resp:
                updated = json.loads(resp.read().decode("utf-8"))
            assert updated["default_model"] == "gemini-4-carbon-low"
            assert updated["role_models"] == {"developer": "gemini-4-neon-high"}
            assert service.runtime.get_model_for_agent("ceo") == "gemini-4-carbon-low"
            assert service.runtime.get_model_for_agent("developer") == "gemini-4-neon-high"

            # Reject malformed model ID with 400
            bad_req = urllib.request.Request(
                f"{base_url}/api/models",
                data=json.dumps({"default_model": "--bad-flag"}).encode("utf-8"),
                method="POST",
                headers={
                    "Content-Type": "application/json",
                    AUTH_HEADER_NAME: token,
                },
            )
            with pytest.raises(urllib.error.HTTPError) as bad_exc:
                urllib.request.urlopen(bad_req)
            assert bad_exc.value.code == 400
    finally:
        server.shutdown()
        server.server_close()


def test_founder_developer_only_constraint_authorizes_direct_developer() -> None:
    """Verify OBJ_5542FB8A fix: Founder 'select only developer role' constraint sets allow_direct_developer=True."""
    from jester_ai_company.ceo_contract import (
        evaluate_team_selection_heuristically,
        parse_and_validate_ceo_plan,
    )
    from jester_ai_company.context import CompanyObjective

    obj = CompanyObjective(
        id="obj_5542fb8a",
        title="Add unit test for synastry score clamping helper",
        description="Create a small standalone unit test file tests/core/test_stage5_smoke_math.py",
        constraints=[
            "focused engineering task: select only developer role",
            "do not involve product, ux, research, or marketing roles",
        ],
    )
    team = evaluate_team_selection_heuristically(obj)
    assert team.selected_roles == ["developer"]
    assert team.allow_direct_developer is True

    raw_plan = json.dumps({
        "schema_version": "1.0",
        "version": 1,
        "objective_id": "obj_5542fb8a",
        "work_items": [
            {
                "work_item_id": "wi_1_dev_smoke_math",
                "role": "developer",
                "objective": "Create standalone unit test file",
                "depends_on": [],
                "expected_outputs": ["code_patch"],
                "priority": 1,
            }
        ],
        "completion_criteria": ["pytest passes"],
    })
    plan = parse_and_validate_ceo_plan(raw_plan, objective=obj, team_selection=team)
    assert plan.allow_direct_developer is True
    assert len(plan.work_items) == 1
    assert plan.work_items[0].role == "developer"

