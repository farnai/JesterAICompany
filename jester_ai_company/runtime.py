"""Antigravity CLI runtime adapter for Jester AI Company.

Provides a clean, bounded execution boundary connecting Python code to the
Antigravity (`agy`) CLI runtime for individual agent execution.

Architecture:
    Python Caller
          ↓
    AntigravityRuntime.execute(agent=..., prompt=...)
          ↓
    agy.exe subprocess (argument array, NO shell=True)
          ↓
    Subagent (e.g. .agents/agents/ceo/agent.md)
          ↓
    AgentExecutionResult (structured output, exit code, duration, logs)
"""

from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
import json
import logging
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from typing import Any, Dict, Iterator, List, Optional, Set

logger = logging.getLogger(__name__)

from .registry import RECOGNIZED_AGENTS

# Per-run active subprocess registry for deterministic cancellation (Stage 2 DEF-016)
_ACTIVE_SUBPROCESSES_LOCK = threading.RLock()
_ACTIVE_SUBPROCESSES_BY_RUN: Dict[str, Set[subprocess.Popen]] = {}
_CANCELLED_RUNTIME_RUNS: Set[str] = set()
_RUNTIME_RUN_CONTEXT = threading.local()

# Model validation & live discovery cache (Control Center Model Selector)
MODEL_ID_PATTERN = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}$")
_MODELS_CACHE_LOCK = threading.Lock()
_MODELS_CACHE: Dict[str, Any] = {"fetched_at": 0.0, "models": []}
_MODELS_CACHE_TTL_SECONDS = 60.0


def validate_model_id(model: Optional[str]) -> Optional[str]:
    """Validate an agy model identifier against a strict safe allowlist pattern.

    Returns None for empty/None (meaning Auto / agy default), or the stripped model ID.
    Raises ValueError on malformed or unsafe characters (prevents CLI flag injection).
    """
    if model is None:
        return None
    if not isinstance(model, str):
        raise ValueError("Model identifier must be a string or null.")
    cleaned = model.strip()
    if not cleaned:
        return None
    if not MODEL_ID_PATTERN.match(cleaned):
        raise ValueError(
            f"Invalid model identifier '{model}'. Must match {MODEL_ID_PATTERN.pattern}."
        )
    return cleaned


def parse_agy_models_output(raw_output: str) -> List[Dict[str, str]]:
    """Parse `agy models` stdout into a structured list of {'id': ..., 'label': ...}."""
    parsed: List[Dict[str, str]] = []
    seen: Set[str] = set()
    for line in (raw_output or "").splitlines():
        stripped = line.strip()
        if not stripped or stripped.lower().startswith("fetching "):
            continue
        if "\t" in stripped:
            model_id, label = stripped.split("\t", 1)
        else:
            parts = stripped.split(None, 1)
            model_id = parts[0]
            label = parts[1] if len(parts) > 1 else parts[0]
        model_id = model_id.strip()
        label = label.strip() or model_id
        if not MODEL_ID_PATTERN.match(model_id) or model_id in seen:
            continue
        seen.add(model_id)
        parsed.append({"id": model_id, "label": label})
    return parsed


def list_available_agy_models(
    force_refresh: bool = False,
    timeout: float = 15.0,
) -> List[Dict[str, str]]:
    """Query `agy models` with a 60-second in-memory cache."""
    now = time.monotonic()
    with _MODELS_CACHE_LOCK:
        if (
            not force_refresh
            and _MODELS_CACHE["models"]
            and (now - float(_MODELS_CACHE["fetched_at"])) < _MODELS_CACHE_TTL_SECONDS
        ):
            return [dict(m) for m in _MODELS_CACHE["models"]]

    agy_bin = shutil.which("agy")
    if not agy_bin:
        return []

    try:
        proc = subprocess.run(
            [agy_bin, "models"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            shell=False,
        )
        if proc.returncode == 0:
            models = parse_agy_models_output(proc.stdout)
            with _MODELS_CACHE_LOCK:
                _MODELS_CACHE["fetched_at"] = time.monotonic()
                _MODELS_CACHE["models"] = models
            return [dict(m) for m in models]
    except Exception as exc:
        logger.warning("Failed to list available agy models: %s", exc)

    with _MODELS_CACHE_LOCK:
        return [dict(m) for m in _MODELS_CACHE["models"]]


@contextmanager
def bind_runtime_run_context(run_id: Optional[str]) -> Iterator[None]:
    """Bind current thread to a CompanyRun ID so child subprocesses can be cancelled deterministically."""
    prev = getattr(_RUNTIME_RUN_CONTEXT, "run_id", None)
    _RUNTIME_RUN_CONTEXT.run_id = run_id
    try:
        yield
    finally:
        _RUNTIME_RUN_CONTEXT.run_id = prev


def get_current_runtime_run_id() -> Optional[str]:
    """Return the bound CompanyRun ID for the current worker thread, if any."""
    return getattr(_RUNTIME_RUN_CONTEXT, "run_id", None)


def is_runtime_run_cancelled(run_id: Optional[str]) -> bool:
    """Return True if the specified run_id has been marked cancelled."""
    if not run_id:
        return False
    with _ACTIVE_SUBPROCESSES_LOCK:
        return run_id in _CANCELLED_RUNTIME_RUNS


def clear_runtime_run_cancellation(run_id: str) -> None:
    """Clear cancellation marker for a run_id (used primarily in tests)."""
    with _ACTIVE_SUBPROCESSES_LOCK:
        _CANCELLED_RUNTIME_RUNS.discard(run_id)


def _register_active_subprocess(run_id: Optional[str], proc: subprocess.Popen) -> None:
    if not run_id:
        return
    with _ACTIVE_SUBPROCESSES_LOCK:
        _ACTIVE_SUBPROCESSES_BY_RUN.setdefault(run_id, set()).add(proc)


def _unregister_active_subprocess(run_id: Optional[str], proc: subprocess.Popen) -> None:
    if not run_id:
        return
    with _ACTIVE_SUBPROCESSES_LOCK:
        procs = _ACTIVE_SUBPROCESSES_BY_RUN.get(run_id)
        if procs is not None:
            procs.discard(proc)
            if not procs:
                _ACTIVE_SUBPROCESSES_BY_RUN.pop(run_id, None)


def cancel_subprocesses_for_run(run_id: str) -> int:
    """Mark a CompanyRun as cancelled and terminate all active child subprocess trees."""
    if not run_id:
        return 0
    with _ACTIVE_SUBPROCESSES_LOCK:
        _CANCELLED_RUNTIME_RUNS.add(run_id)
        procs = list(_ACTIVE_SUBPROCESSES_BY_RUN.get(run_id, set()))
    killed = 0
    for proc in procs:
        try:
            pid = getattr(proc, "pid", None)
            if pid and proc.poll() is None:
                kill_process_tree(pid)
                killed += 1
        except Exception as exc:
            logger.warning("Failed to cancel subprocess for run '%s': %s", run_id, exc)
    return killed


class AntigravityRuntimeError(Exception):
    """Base exception for Antigravity runtime adapter errors."""
    pass


class InvalidAgentError(AntigravityRuntimeError, ValueError):
    """Raised when an unapproved or unrecognized agent role is requested."""
    pass


class PromptBudgetExceededError(AntigravityRuntimeError, ValueError):
    """Raised fail-closed when a prompt exceeds safe delivery budget instead of silently truncating (DEF-018)."""
    pass


MAX_CLI_ARG_PROMPT_LEN: int = 28000
MAX_TOTAL_PROMPT_LEN: int = 250000


def kill_process_tree(pid: int) -> bool:
    """Safely terminate a process and all of its child processes across platforms (Stage 2 DEF-025).

    Returns True if the process tree was terminated or had already exited, False otherwise.
    """
    if not pid or pid <= 0:
        return True
    try:
        if sys.platform == "win32":
            res = subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
                timeout=10.0,
            )
            # Exit code 0 = terminated; 128 = process not found (already exited)
            if res.returncode in (0, 128):
                return True
            # Fallback to os.kill if taskkill returned a non-standard code
            try:
                os.kill(pid, signal.SIGTERM)
                return True
            except ProcessLookupError:
                return True
            except OSError:
                return False
        else:
            try:
                os.killpg(os.getpgid(pid), signal.SIGKILL)
                return True
            except ProcessLookupError:
                return True
            except Exception:
                try:
                    os.kill(pid, signal.SIGKILL)
                    return True
                except ProcessLookupError:
                    return True
                except Exception:
                    return False
    except Exception as exc:
        logger.warning("Failed to terminate process tree for PID %s: %s", pid, exc)
        return False


@dataclass
class AgentExecutionResult:
    """Structured outcome of an Antigravity agent CLI execution."""
    agent: str
    success: bool
    stdout: str
    stderr: str
    exit_code: int
    duration_ms: float
    timed_out: bool = False
    command: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize result to a dictionary."""
        return asdict(self)


class AntigravityRuntime:
    """Runtime adapter executing Antigravity subagents via the agy CLI.

    Responsible strictly for:
    - locating the absolute repository root
    - validating agent roles against registered company agents
    - constructing the verified agy command
    - invoking the agy executable via argument array (NO shell=True)
    - capturing stdout, stderr, exit code, and execution duration
    - enforcing timeout boundaries
    - returning structured AgentExecutionResult objects

    This adapter is NOT responsible for:
    - task routing, planning, or delegation
    - business logic or state transitions
    - QA verification or retry loops
    """

    def __init__(
        self,
        repo_root: Optional[Path] = None,
        default_timeout: float = 600.0,
        default_model: Optional[str] = None,
        role_models: Optional[Dict[str, str]] = None,
    ):
        self.repo_root = (repo_root or Path(__file__).resolve().parent.parent).resolve()
        self.default_timeout = max(1.0, float(default_timeout))
        self._valid_roles: Set[str] = {agent["role"].lower() for agent in RECOGNIZED_AGENTS}
        self._model_lock = threading.RLock()
        env_model = os.environ.get("AGY_MODEL")
        self._default_model: Optional[str] = validate_model_id(
            default_model if default_model is not None else env_model
        )
        self._role_models: Dict[str, str] = {}
        if role_models:
            for r, m in role_models.items():
                self.set_role_model(r, m)

    @property
    def default_model(self) -> Optional[str]:
        """Return the globally configured model override, or None for agy default."""
        with self._model_lock:
            return self._default_model

    @property
    def role_models(self) -> Dict[str, str]:
        """Return a copy of per-role model overrides."""
        with self._model_lock:
            return dict(self._role_models)

    def set_default_model(self, model: Optional[str]) -> Optional[str]:
        """Set or clear (None/empty) the global model override for all agents."""
        validated = validate_model_id(model)
        with self._model_lock:
            self._default_model = validated
            return self._default_model

    def set_role_model(self, role: str, model: Optional[str]) -> Optional[str]:
        """Set or clear (None/empty) a model override for a specific recognized agent role."""
        normalized_role = (role or "").strip().lower()
        if normalized_role not in self._valid_roles:
            raise InvalidAgentError(
                f"Invalid agent '{role}'. Must be one of registered roles: {sorted(self._valid_roles)}"
            )
        validated = validate_model_id(model)
        with self._model_lock:
            if validated is None:
                self._role_models.pop(normalized_role, None)
            else:
                self._role_models[normalized_role] = validated
            return validated

    def get_model_for_agent(self, agent: str) -> Optional[str]:
        """Resolve effective model for an agent: role override -> global default -> None (Auto)."""
        normalized = (agent or "").strip().lower()
        with self._model_lock:
            return self._role_models.get(normalized) or self._default_model

    def get_model_config(self) -> Dict[str, Any]:
        """Return thread-safe snapshot of current model configuration."""
        with self._model_lock:
            return {
                "default_model": self._default_model or "",
                "role_models": dict(self._role_models),
            }

    @property
    def valid_roles(self) -> Set[str]:
        """Return the set of recognized agent roles."""
        return set(self._valid_roles)

    def validate_agent(self, agent: str) -> str:
        """Validate that the requested agent is a registered Jester AI Company agent.

        Args:
            agent: The role identifier (e.g. 'ceo', 'developer').

        Returns:
            Normalized lowercase agent role string.

        Raises:
            InvalidAgentError: If agent is empty, not recognized, or missing agent.md.
        """
        if not agent or not isinstance(agent, str):
            raise InvalidAgentError("Agent name must be a non-empty string.")

        normalized = agent.strip().lower()
        if normalized not in self._valid_roles:
            raise InvalidAgentError(
                f"Invalid agent '{agent}'. Must be one of registered roles: {sorted(self._valid_roles)}"
            )

        agent_md = self.repo_root / ".agents" / "agents" / normalized / "agent.md"
        if not agent_md.is_file():
            raise InvalidAgentError(
                f"Agent definition file not found for '{normalized}' at '{agent_md}'"
            )

        return normalized

    def build_command(
        self,
        agent: str,
        prompt: str,
        workspace_dir: Optional[Path] = None,
        *,
        use_stdin: bool = False,
    ) -> List[str]:
        """Construct the verified agy command argument array.

        IMPORTANT SECURITY NOTE:
        '--dangerously-skip-permissions' is temporarily allowed ONLY because this
        is a local development runtime milestone. It must NOT become the production
        permission model. Formal permissions and access boundaries remain tracked as
        deferred capabilities in BACKLOG.md.

        DEF-018: Never silently truncate prompts at 28,000 chars (which drops trailing
        JSON output schemas). Prompts > MAX_CLI_ARG_PROMPT_LEN must be delivered via
        stdin (`use_stdin=True`) up to MAX_TOTAL_PROMPT_LEN, or fail closed with
        PromptBudgetExceededError.

        The executable is strictly 'agy'; user input cannot alter binary or flags.
        """
        validated_agent = self.validate_agent(agent)
        cleaned_prompt = (prompt or "").strip()
        if not cleaned_prompt:
            raise ValueError("Prompt must not be empty.")

        if len(cleaned_prompt) > MAX_TOTAL_PROMPT_LEN:
            raise PromptBudgetExceededError(
                f"Prompt length ({len(cleaned_prompt)} chars) exceeds hard maximum budget "
                f"({MAX_TOTAL_PROMPT_LEN} chars). Refusing to silently truncate output schema."
            )

        target_workspace = (
            Path(workspace_dir).resolve() if workspace_dir is not None else self.repo_root
        )
        effective_model = self.get_model_for_agent(validated_agent)
        model_args: List[str] = ["--model", effective_model] if effective_model else []

        if use_stdin:
            return [
                "agy",
                "--add-dir",
                str(target_workspace),
                "--agent",
                validated_agent,
                *model_args,
                "--dangerously-skip-permissions",
                "--input-format",
                "stream-json",
                "--output-format",
                "stream-json",
            ]

        if len(cleaned_prompt) > MAX_CLI_ARG_PROMPT_LEN:
            raise PromptBudgetExceededError(
                f"Prompt length ({len(cleaned_prompt)} chars) exceeds Windows CLI argument limit "
                f"({MAX_CLI_ARG_PROMPT_LEN} chars) when use_stdin=False. Use stdin delivery instead of truncation."
            )

        return [
            "agy",
            "--add-dir",
            str(target_workspace),
            "--agent",
            validated_agent,
            *model_args,
            "--dangerously-skip-permissions",
            "-p",
            cleaned_prompt,
        ]

    def execute(
        self,
        agent: str,
        prompt: str,
        timeout: Optional[float] = None,
        workspace_dir: Optional[Path] = None,
        env: Optional[Dict[str, str]] = None,
    ) -> AgentExecutionResult:
        """Execute a validated agent prompt through the Antigravity CLI runtime.

        Args:
            agent: Recognized agent role name (e.g. 'ceo').
            prompt: Text prompt instruction for the agent.
            timeout: Optional maximum seconds to wait before aborting (defaults to self.default_timeout).
            workspace_dir: Optional isolated workspace directory (e.g. detached worktree).
            env: Optional sanitized environment dictionary for child process execution.

        Returns:
            AgentExecutionResult containing stdout, stderr, exit code, duration, and success flag.
        """
        validated_agent = self.validate_agent(agent)
        cleaned_prompt = (prompt or "").strip()
        if not cleaned_prompt:
            raise ValueError("Prompt must not be empty.")
        if len(cleaned_prompt) > MAX_TOTAL_PROMPT_LEN:
            raise PromptBudgetExceededError(
                f"Prompt length ({len(cleaned_prompt)} chars) exceeds hard maximum budget "
                f"({MAX_TOTAL_PROMPT_LEN} chars). Refusing to silently truncate output schema."
            )

        use_stdin = len(cleaned_prompt) > MAX_CLI_ARG_PROMPT_LEN
        cmd = self.build_command(
            validated_agent,
            cleaned_prompt,
            workspace_dir=workspace_dir,
            use_stdin=use_stdin,
        )
        exec_timeout = float(timeout) if timeout is not None else self.default_timeout
        target_cwd = (
            str(workspace_dir.resolve()) if workspace_dir is not None else str(self.repo_root)
        )

        active_run_id = get_current_runtime_run_id()
        if active_run_id and is_runtime_run_cancelled(active_run_id):
            return AgentExecutionResult(
                agent=validated_agent,
                success=False,
                stdout="",
                stderr=f"Agent execution cancelled for run '{active_run_id}'.",
                exit_code=-2,
                duration_ms=0.0,
                timed_out=False,
                command=cmd,
            )

        max_transient_retries = 2
        for attempt in range(max_transient_retries + 1):
            if active_run_id and is_runtime_run_cancelled(active_run_id):
                return AgentExecutionResult(
                    agent=validated_agent,
                    success=False,
                    stdout="",
                    stderr=f"Agent execution cancelled for run '{active_run_id}'.",
                    exit_code=-2,
                    duration_ms=0.0,
                    timed_out=False,
                    command=cmd,
                )
            start_time = time.perf_counter()
            proc = None
            try:
                # Strictly NO shell=True; invoked as argument array
                popen_kwargs: Dict[str, Any] = {
                    "cwd": target_cwd,
                    "env": env,
                    "stdout": subprocess.PIPE,
                    "stderr": subprocess.PIPE,
                    "text": True,
                    "encoding": "utf-8",
                    "errors": "replace",
                    "shell": False,
                }
                if use_stdin:
                    popen_kwargs["stdin"] = subprocess.PIPE
                proc = subprocess.Popen(cmd, **popen_kwargs)
                _register_active_subprocess(active_run_id, proc)
                try:
                    if use_stdin:
                        stdin_ndjson = (
                            json.dumps(
                                {"event": "user", "message": {"content": cleaned_prompt}},
                                ensure_ascii=False,
                            )
                            + "\n"
                        )
                        raw_stdout, stderr_str = proc.communicate(
                            input=stdin_ndjson, timeout=exec_timeout
                        )
                        stdout_str = raw_stdout
                        # Extract clean response text from stream-json NDJSON output
                        if raw_stdout:
                            extracted_response: Optional[str] = None
                            text_deltas: List[str] = []
                            for line in raw_stdout.splitlines():
                                sline = line.strip()
                                if not sline.startswith("{"):
                                    continue
                                try:
                                    evt = json.loads(sline)
                                except Exception:
                                    continue
                                if not isinstance(evt, dict):
                                    continue
                                if evt.get("event") == "step_update":
                                    su = evt.get("step_update") or {}
                                    if isinstance(su, dict) and su.get("text_delta"):
                                        text_deltas.append(str(su["text_delta"]))
                                elif evt.get("event") == "result":
                                    res_obj = evt.get("result") or {}
                                    if isinstance(res_obj, dict):
                                        if "response" in res_obj and res_obj["response"] is not None:
                                            extracted_response = str(res_obj["response"])
                                        if res_obj.get("status") == "ERROR" and res_obj.get("error"):
                                            stderr_str = f"{stderr_str}\n{res_obj['error']}".strip()
                            if extracted_response is not None:
                                stdout_str = extracted_response
                            elif text_deltas:
                                stdout_str = "".join(text_deltas)
                    else:
                        stdout_str, stderr_str = proc.communicate(timeout=exec_timeout)
                    exit_code = proc.returncode
                except subprocess.TimeoutExpired as exc:
                    kill_process_tree(proc.pid)
                    try:
                        out_b, err_b = proc.communicate(timeout=3.0)
                        stdout_str = (exc.output or "") + (out_b or "")
                        stderr_str = (exc.stderr or "") + (err_b or "")
                    except Exception:
                        stdout_str = exc.output or ""
                        stderr_str = exc.stderr or ""

                    # Bounded diagnostic output
                    if len(stdout_str) > 4000:
                        stdout_str = "...[truncated]...\n" + stdout_str[-4000:]
                    if len(stderr_str) > 4000:
                        stderr_str = "...[truncated]...\n" + stderr_str[-4000:]

                    duration_ms = (time.perf_counter() - start_time) * 1000.0
                    timeout_msg = f"Agent execution timed out after {exec_timeout:.1f} seconds."
                    full_stderr = f"{stderr_str}\n{timeout_msg}".strip() if stderr_str else timeout_msg

                    return AgentExecutionResult(
                        agent=validated_agent,
                        success=False,
                        stdout=stdout_str,
                        stderr=full_stderr,
                        exit_code=-1,
                        duration_ms=round(duration_ms, 2),
                        timed_out=True,
                        command=cmd,
                    )
                finally:
                    _unregister_active_subprocess(active_run_id, proc)

                duration_ms = (time.perf_counter() - start_time) * 1000.0

                if active_run_id and is_runtime_run_cancelled(active_run_id):
                    return AgentExecutionResult(
                        agent=validated_agent,
                        success=False,
                        stdout=stdout_str,
                        stderr=(stderr_str + f"\nAgent execution cancelled for run '{active_run_id}'.").strip(),
                        exit_code=-2,
                        duration_ms=round(duration_ms, 2),
                        timed_out=False,
                        command=cmd,
                    )

                if exit_code != 0 and attempt < max_transient_retries:
                    combined_err = f"{stdout_str or ''} {stderr_str or ''}".lower()
                    if (
                        "503" in combined_err
                        or "unavailable" in combined_err
                        or "429" in combined_err
                        or "resource_exhausted" in combined_err
                    ):
                        time.sleep(2.0 * (attempt + 1))
                        continue

                return AgentExecutionResult(
                    agent=validated_agent,
                    success=(exit_code == 0),
                    stdout=stdout_str,
                    stderr=stderr_str,
                    exit_code=exit_code,
                    duration_ms=round(duration_ms, 2),
                    timed_out=False,
                    command=cmd,
                )
            except FileNotFoundError as exc:
                duration_ms = (time.perf_counter() - start_time) * 1000.0
                return AgentExecutionResult(
                    agent=validated_agent,
                    success=False,
                    stdout="",
                    stderr=f"Antigravity CLI executable 'agy' not found on system PATH: {exc} (binary={cmd[0]}, cwd={target_cwd}, cmd_len={len(' '.join(cmd))})",
                    exit_code=127,
                    duration_ms=round(duration_ms, 2),
                    timed_out=False,
                    command=cmd,
                )
            except Exception as exc:
                if proc is not None and proc.poll() is None:
                    kill_process_tree(proc.pid)
                duration_ms = (time.perf_counter() - start_time) * 1000.0
                return AgentExecutionResult(
                    agent=validated_agent,
                    success=False,
                    stdout="",
                    stderr=f"Unexpected error executing agent '{validated_agent}': {exc}",
                    exit_code=1,
                    duration_ms=round(duration_ms, 2),
                    timed_out=False,
                    command=cmd,
                )
