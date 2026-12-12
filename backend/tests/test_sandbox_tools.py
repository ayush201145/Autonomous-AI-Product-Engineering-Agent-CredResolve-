from __future__ import annotations

from pathlib import Path

import pytest

from app.core.config import settings
from app.tools.db_inspector import query_readonly_db, validate_readonly_sql
from app.tools.log_reader import query_logs
from app.tools.policy import ToolPermissionError, execute_tool_with_policy
from app.tools.repo_inspector import list_repo_files, read_repo_file, search_code
from app.tools.sandbox_runner import run_sandbox_tests


def test_repo_inspector_blocks_path_traversal() -> None:
    listed = list_repo_files()
    assert "services/collections.py" in listed["files"]

    with pytest.raises(ValueError, match="Path traversal blocked"):
        read_repo_file("../../.env")

    hits = search_code("REVERSED")
    assert any("services/collections.py" in h["path"] for h in hits["hits"])


def test_readonly_sql_inspector_rejects_mutations() -> None:
    for unsafe in [
        "DELETE FROM collection_payments",
        "SELECT * FROM collection_payments; DROP TABLE collection_payments",
        "PRAGMA table_info(collection_payments)",
        "INSERT INTO collection_payments VALUES (1,2,3)",
    ]:
        with pytest.raises(ValueError):
            validate_readonly_sql(unsafe)

    res = query_readonly_db("SELECT status, COUNT(*) as cnt, SUM(amount) as total FROM collection_payments GROUP BY status")
    assert res["row_count"] >= 3
    statuses = {r["status"]: r for r in res["rows"]}
    assert statuses["REVERSED"]["cnt"] == 2
    assert statuses["REVERSED"]["total"] == 25000.0


def test_log_reader_filters_levels_and_keywords() -> None:
    res = query_logs(level="WARNING", keyword="REVERSED")
    assert len(res["entries"]) >= 1
    assert "collections.py" in res["entries"][0]["line"]


def test_sandbox_prevents_test_tampering_and_validates_collections_fix() -> None:
    # Refuses editing test files
    with pytest.raises(ValueError, match="prohibited from modifying test files"):
        run_sandbox_tests(
            target_test_path="tests/test_collections.py",
            proposed_file_edits={"tests/test_collections.py": "def test_fake(): assert True\n"},
        )

    # Baseline fails on buggy collections.py
    baseline = run_sandbox_tests(target_test_path="tests/test_collections.py")
    assert baseline["passed"] is False
    assert baseline["exit_code"] != 0

    # Patch inside isolated sandbox fixes collections test without modifying live sample_app
    orig_path = (settings.resolved_sandbox_source / "services" / "collections.py").resolve()
    orig_text = orig_path.read_text(encoding="utf-8")
    fixed_text = orig_text.replace(
        """        if status == "REVERSED":
            reversed_amount += float(amount)
        # Bug: REVERSED rows are still accumulated into net_collected and paid_accounts
        paid_accounts.add(account_id)
        gross_collected += float(amount)
        net_collected += float(amount)""",
        """        gross_collected += float(amount)
        if status == "REVERSED":
            reversed_amount += float(amount)
            continue
        paid_accounts.add(account_id)
        net_collected += float(amount)""",
    )
    patched_run = run_sandbox_tests(
        target_test_path="tests/test_collections.py",
        proposed_file_edits={"services/collections.py": fixed_text},
    )
    assert patched_run["passed"] is True
    assert patched_run["exit_code"] == 0
    assert "services/collections.py" in patched_run["diffs"]
    # Live source file untouched!
    assert "Bug: REVERSED rows are still accumulated" in orig_path.read_text(encoding="utf-8")


def test_tool_policy_denies_unauthorized_role(test_db) -> None:
    session, _ = test_db
    with pytest.raises(ToolPermissionError):
        execute_tool_with_policy(
            session,
            org_id=1,
            actor_user_id=1,
            caller_role="ops_analyst",
            tool_name="apply_approved_patch",
            arguments={"file": "services/collections.py"},
            handler=lambda: {"summary": "should never run"},
        )
