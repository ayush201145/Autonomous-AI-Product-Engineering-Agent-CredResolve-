from __future__ import annotations

import difflib
import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

from app.core.config import settings


def _validate_edit_path(relative_path: str) -> str:
    normalized = relative_path.replace("\\", "/").lstrip("/")
    if not normalized or ".." in Path(normalized).parts:
        raise ValueError(f"Unsafe sandbox path: '{relative_path}'")
    if normalized.startswith("tests/") or "/tests/" in normalized:
        raise ValueError("Agents are prohibited from modifying test files inside the sandbox")
    if normalized.endswith(".db") or normalized.startswith("config/"):
        raise ValueError(f"Modifying protected path '{normalized}' requires compliance/admin override")
    return normalized


def create_patch_diff(relative_path: str, new_content: str) -> str:
    source_root = settings.resolved_sandbox_source.resolve()
    norm = _validate_edit_path(relative_path)
    target = (source_root / norm).resolve()
    if source_root not in target.parents or not target.is_file():
        raise FileNotFoundError(f"Target file not found in sandbox source: {relative_path}")
    original = target.read_text(encoding="utf-8").splitlines(keepends=True)
    updated = new_content.splitlines(keepends=True)
    return "".join(
        difflib.unified_diff(
            original,
            updated,
            fromfile=f"a/{norm}",
            tofile=f"b/{norm}",
        )
    )


def run_sandbox_tests(
    target_test_path: str = "tests",
    proposed_file_edits: dict[str, str] | None = None,
    injected_failure_note: str | None = None,
) -> dict[str, Any]:
    """Copy sample_app into an isolated workdir, optionally apply edits, and run pytest."""
    source_root = settings.resolved_sandbox_source.resolve()
    work_base = settings.resolved_sandbox_workdir.resolve()
    work_base.mkdir(parents=True, exist_ok=True)

    run_id = uuid.uuid4().hex[:10]
    run_parent = work_base / f"run_{run_id}"
    sandbox_repo = run_parent / "sample_app"

    try:
        shutil.copytree(
            source_root,
            sandbox_repo,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache"),
        )

        diffs: dict[str, str] = {}
        if proposed_file_edits:
            for rel_path, new_text in proposed_file_edits.items():
                norm = _validate_edit_path(rel_path)
                target = (sandbox_repo / norm).resolve()
                if sandbox_repo not in target.parents or not target.is_file():
                    raise FileNotFoundError(f"Cannot edit non-existent sandbox file: {norm}")
                original = target.read_text(encoding="utf-8").splitlines(keepends=True)
                updated = new_text.splitlines(keepends=True)
                diffs[norm] = "".join(
                    difflib.unified_diff(original, updated, fromfile=f"a/{norm}", tofile=f"b/{norm}")
                )
                target.write_text(new_text, encoding="utf-8")

        if injected_failure_note:
            # Deliberate failure injection for evaluator/Scenario 5 resilience verification
            injected_test = sandbox_repo / "tests" / "test_injected_regression.py"
            safe_msg = injected_failure_note.replace('"', "'")
            injected_test.write_text(
                f'def test_evaluator_injected_invariant() -> None:\n    assert False, "{safe_msg}"\n',
                encoding="utf-8",
            )

        safe_env = {
            "PATH": os.environ.get("PATH", ""),
            "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
            "TEMP": os.environ.get("TEMP", ""),
            "TMP": os.environ.get("TMP", ""),
            "PYTHONPATH": str(run_parent),
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        test_target = (sandbox_repo / target_test_path).resolve()
        if test_target != sandbox_repo and sandbox_repo not in test_target.parents:
            raise ValueError("Invalid test target outside sandbox")

        cmd = [sys.executable, "-m", "pytest", target_test_path]
        if injected_failure_note and target_test_path != "tests":
            cmd.append("tests/test_injected_regression.py")
        cmd.extend(["-v", "--tb=short"])
        proc = subprocess.run(
            cmd,
            cwd=str(sandbox_repo),
            env=safe_env,
            capture_output=True,
            text=True,
            timeout=settings.SANDBOX_TEST_TIMEOUT_SECONDS,
        )
        combined_output = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
        return {
            "run_id": run_id,
            "command": f"pytest {target_test_path} -v --tb=short",
            "exit_code": proc.returncode,
            "passed": proc.returncode == 0,
            "output": combined_output.strip(),
            "diffs": diffs,
            "summary": f"Sandbox pytest exited {proc.returncode} ({'PASSED' if proc.returncode == 0 else 'FAILED'})",
        }
    finally:
        shutil.rmtree(run_parent, ignore_errors=True)
