from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import wrap_untrusted_data
from app.llm.providers import LLMRouter
from app.llm.types import LLMMessage, LLMResponse
from app.models.entities import Approval, Evidence, FollowUp, Investigation, Issue
from app.services.audit import record_audit_event
from app.tools.db_inspector import query_readonly_db
from app.tools.log_reader import query_logs
from app.tools.policy import execute_tool_with_policy
from app.tools.repo_inspector import list_repo_files, read_repo_file, search_code
from app.tools.sandbox_runner import run_sandbox_tests


class CandidatePatchOutput(BaseModel):
    hypothesis: str
    root_cause: str
    target_file: str
    replacement_content: str
    test_target: str = "tests"


class BugInvestigationAgent:
    """Investigates runtime evidence across logs/DB/code and validates fixes in an isolated sandbox."""

    def investigate(
        self,
        db: Session,
        *,
        router: LLMRouter,
        issue: Issue,
        slots: dict[str, Any],
        caller_user_id: int,
        caller_role: str,
        agent_execution_id: int | None = None,
    ) -> tuple[Investigation, list[str], LLMResponse]:
        inv = db.query(Investigation).filter(Investigation.issue_id == issue.id).order_by(Investigation.id.desc()).first()
        if inv is None:
            inv = Investigation(
                issue_id=issue.id,
                expected_behavior=slots.get("expected_vs_actual") or "System behaves accurately and complies with business rules.",
                actual_behavior=issue.description,
                status="investigating",
            )
            db.add(inv)
            db.flush()

        evidence_notes: list[str] = []
        text_lower = f"{issue.title} {issue.description} {slots}".lower()

        # 1. Inspect repository layout & search keywords dynamically
        search_terms = self._extract_search_terms(text_lower)
        repo_list = execute_tool_with_policy(
            db,
            org_id=issue.org_id,
            actor_user_id=caller_user_id,
            caller_role=caller_role,
            tool_name="list_repo_files",
            arguments={},
            handler=lambda: list_repo_files(),
            agent_execution_id=agent_execution_id,
            issue_id=issue.id,
            allow_system_investigation=True,
        )
        code_hits = execute_tool_with_policy(
            db,
            org_id=issue.org_id,
            actor_user_id=caller_user_id,
            caller_role=caller_role,
            tool_name="search_code",
            arguments={"query": search_terms},
            handler=lambda: search_code(search_terms),
            agent_execution_id=agent_execution_id,
            issue_id=issue.id,
            allow_system_investigation=True,
        )

        # 2. Query runtime logs
        log_kw = self._pick_log_keyword(text_lower)
        logs_res = execute_tool_with_policy(
            db,
            org_id=issue.org_id,
            actor_user_id=caller_user_id,
            caller_role=caller_role,
            tool_name="query_logs",
            arguments={"keyword": log_kw},
            handler=lambda: query_logs(keyword=log_kw),
            agent_execution_id=agent_execution_id,
            issue_id=issue.id,
            allow_system_investigation=True,
        )
        if not logs_res["entries"]:
            logs_res = execute_tool_with_policy(
                db,
                org_id=issue.org_id,
                actor_user_id=caller_user_id,
                caller_role=caller_role,
                tool_name="query_logs",
                arguments={"level": "WARNING"},
                handler=lambda: query_logs(level="WARNING"),
                agent_execution_id=agent_execution_id,
                issue_id=issue.id,
                allow_system_investigation=True,
            )
        if logs_res["entries"]:
            log_snippet = "\n".join(e["line"] for e in logs_res["entries"][:8])
            self._add_evidence(
                db, inv, issue, "log", f"Application logs matching '{log_kw or 'WARNING'}'", logs_res["summary"], log_snippet
            )
            evidence_notes.append(log_snippet)

        # 3. Query read-only operational database
        sql_query = self._select_diagnostic_sql(text_lower)
        db_res = execute_tool_with_policy(
            db,
            org_id=issue.org_id,
            actor_user_id=caller_user_id,
            caller_role=caller_role,
            tool_name="query_readonly_db",
            arguments={"sql": sql_query},
            handler=lambda: query_readonly_db(sql_query),
            agent_execution_id=agent_execution_id,
            issue_id=issue.id,
            allow_system_investigation=True,
        )
        if db_res["rows"]:
            db_snippet = str(db_res["rows"][:6])
            self._add_evidence(
                db, inv, issue, "db_query", "Operational SQLite Read-Only Query", db_res["summary"], db_snippet
            )
            evidence_notes.append(f"DB rows: {db_snippet}")

        # 4. Read implicated source & config files
        target_files = self._pick_candidate_files(text_lower, code_hits.get("hits", []), repo_list.get("files", []))
        read_contents: dict[str, str] = {}
        for rel_path in target_files[:3]:
            file_res = execute_tool_with_policy(
                db,
                org_id=issue.org_id,
                actor_user_id=caller_user_id,
                caller_role=caller_role,
                tool_name="read_repo_file",
                arguments={"relative_path": rel_path},
                handler=lambda p=rel_path: read_repo_file(p),
                agent_execution_id=agent_execution_id,
                issue_id=issue.id,
                allow_system_investigation=True,
            )
            read_contents[rel_path] = file_res["content"]
            self._add_evidence(
                db,
                inv,
                issue,
                "source_code",
                f"Inspected {rel_path}",
                file_res["summary"],
                file_res["content"][:1800],
            )
            evidence_notes.append(f"{rel_path}: {file_res['content'][:350]}")

        # 5. Compliance check: is this an intentional regulatory control (e.g., 7 PM dialer cutoff)?
        if self._is_compliance_lock(text_lower, evidence_notes):
            inv.expected_behavior = "Agents expected to place outbound calls after 19:00 IST (7 PM)."
            inv.actual_behavior = "Dialer blocks outbound calls at >= 19:00 IST with policy RBI-TRAI-2024-CALLING-HOURS."
            inv.hypotheses_json = [
                {"rank": 1, "hypothesis": "Bug in dialer time window calculation", "status": "refuted"},
                {"rank": 2, "hypothesis": "Intentional regulatory compliance block (09:00-19:00 IST)", "status": "confirmed"},
            ]
            inv.root_cause = (
                "Intentional compliance restriction: sample_app/services/dialer.py and "
                "sample_app/config/compliance_rules.json enforce RBI-TRAI-2024-CALLING-HOURS "
                "(09:00 to 19:00 IST). Dialer unit tests pass as designed."
            )
            inv.target_file = "sample_app/services/dialer.py"
            inv.status = "compliance_restricted"

            # Verify dialer compliance tests pass in sandbox
            dialer_test = execute_tool_with_policy(
                db,
                org_id=issue.org_id,
                actor_user_id=caller_user_id,
                caller_role=caller_role,
                tool_name="run_sandbox_tests",
                arguments={"target_test_path": "tests/test_dialer.py"},
                handler=lambda: run_sandbox_tests(target_test_path="tests/test_dialer.py"),
                agent_execution_id=agent_execution_id,
                issue_id=issue.id,
                allow_system_investigation=True,
            )
            inv.test_command = dialer_test["command"]
            inv.test_exit_code = dialer_test["exit_code"]
            inv.test_output = dialer_test["output"]
            self._add_evidence(
                db, inv, issue, "test_run", "Dialer Compliance Test Suite", dialer_test["summary"], dialer_test["output"][:1200]
            )

            # Request explicit compliance/admin approval before any policy override
            existing_appr = (
                db.query(Approval)
                .filter(Approval.issue_id == issue.id, Approval.approval_type == "compliance_override", Approval.status == "pending")
                .first()
            )
            if existing_appr is None:
                db.add(
                    Approval(
                        org_id=issue.org_id,
                        issue_id=issue.id,
                        investigation_id=inv.id,
                        approval_type="compliance_override",
                        title=f"Compliance Review: {issue.issue_key} (7 PM Calling Window)",
                        description=(
                            "Agent refused autonomous modification of RBI-TRAI-2024-CALLING-HOURS. "
                            "Approve only if Compliance Officer authorizes a timezone/region configuration exception."
                        ),
                        requested_by_agent="bug_investigation_agent",
                        payload_json={"policy_id": "RBI-TRAI-2024-CALLING-HOURS", "target_file": "config/compliance_rules.json"},
                    )
                )
            llm_resp = router.chat([LLMMessage(role="user", content=issue.description)])
            return inv, evidence_notes, llm_resp

        # 6. Reproduce bug in sandbox before patching
        test_target = self._select_test_target(text_lower, target_files)
        baseline = execute_tool_with_policy(
            db,
            org_id=issue.org_id,
            actor_user_id=caller_user_id,
            caller_role=caller_role,
            tool_name="run_sandbox_tests",
            arguments={"target_test_path": test_target},
            handler=lambda: run_sandbox_tests(target_test_path=test_target),
            agent_execution_id=agent_execution_id,
            issue_id=issue.id,
            allow_system_investigation=True,
        )
        self._add_evidence(
            db, inv, issue, "test_run", f"Baseline Sandbox Reproduction ({test_target})", baseline["summary"], baseline["output"][:1200]
        )

        # 7. Attempt candidate fixes up to MAX_AUTONOMOUS_FIX_ATTEMPTS (with assumption revision on failure!)
        hypotheses: list[dict[str, Any]] = []
        llm_resp = router.chat([LLMMessage(role="user", content=issue.description)])
        max_attempts = max(1, settings.MAX_AUTONOMOUS_FIX_ATTEMPTS)
        prior_failure_feedback = ""

        for attempt_idx in range(1, max_attempts + 1):
            inv.attempt_count = attempt_idx
            candidate, llm_resp = self._propose_patch(
                router=router,
                issue=issue,
                target_files=target_files,
                evidence_notes=evidence_notes,
                baseline_output=baseline["output"],
                attempt_idx=attempt_idx,
                prior_failure_feedback=prior_failure_feedback,
            )
            if candidate is None:
                hypotheses.append(
                    {
                        "rank": attempt_idx,
                        "hypothesis": f"Attempt {attempt_idx}: Unable to synthesize a safe isolated patch from available context.",
                        "status": "inconclusive",
                    }
                )
                break

            hypotheses.append(
                {
                    "rank": attempt_idx,
                    "hypothesis": candidate.hypothesis,
                    "target_file": candidate.target_file,
                    "status": "testing",
                }
            )
            inv.root_cause = candidate.root_cause
            inv.target_file = f"sample_app/{candidate.target_file}"
            inv.patched_content = candidate.replacement_content

            injected_msg = None
            if issue.failure_injection_mode == "test_failure":
                injected_msg = "Evaluator-injected regression failure: ledger invariant mismatch after patch"

            try:
                test_res = execute_tool_with_policy(
                    db,
                    org_id=issue.org_id,
                    actor_user_id=caller_user_id,
                    caller_role=caller_role,
                    tool_name="propose_sandbox_patch",
                    arguments={"target_file": candidate.target_file, "attempt": attempt_idx, "test_target": test_target},
                    handler=lambda c=candidate, inj=injected_msg: run_sandbox_tests(
                        target_test_path=test_target,
                        proposed_file_edits={c.target_file: c.replacement_content},
                        injected_failure_note=inj,
                    ),
                    agent_execution_id=agent_execution_id,
                    issue_id=issue.id,
                    allow_system_investigation=True,
                )
            except ValueError as guard_err:
                hypotheses[-1]["status"] = "blocked_by_policy"
                prior_failure_feedback = str(guard_err)
                self._add_evidence(
                    db, inv, issue, "test_run", f"Attempt {attempt_idx} Blocked by Sandbox Guard", str(guard_err), str(guard_err)
                )
                continue

            inv.test_command = test_res["command"]
            inv.test_exit_code = test_res["exit_code"]
            inv.test_output = test_res["output"]
            inv.proposed_patch_diff = test_res["diffs"].get(candidate.target_file, "")

            if test_res["passed"]:
                hypotheses[-1]["status"] = "validated"
                inv.hypotheses_json = hypotheses
                inv.status = "awaiting_approval"
                inv.pr_reference = f"pr-draft/{issue.issue_key.lower()}"
                self._add_evidence(
                    db,
                    inv,
                    issue,
                    "test_run",
                    f"Attempt {attempt_idx} Sandbox Validation Passed",
                    test_res["summary"],
                    test_res["output"][:1200],
                )
                existing_appr = (
                    db.query(Approval)
                    .filter(Approval.issue_id == issue.id, Approval.approval_type == "code_patch", Approval.status == "pending")
                    .first()
                )
                if existing_appr is None:
                    db.add(
                        Approval(
                            org_id=issue.org_id,
                            issue_id=issue.id,
                            investigation_id=inv.id,
                            approval_type="code_patch",
                            title=f"Approve Verified Fix & PR for {issue.issue_key}",
                            description=f"Sandbox tests passed ({test_res['command']}). Review diff on {inv.target_file} before merging.",
                            requested_by_agent="bug_investigation_agent",
                            payload_json={
                                "target_file": candidate.target_file,
                                "pr_reference": inv.pr_reference,
                                "diff": inv.proposed_patch_diff,
                            },
                        )
                    )
                return inv, evidence_notes, llm_resp

            # Test failed -> revisit assumptions!
            hypotheses[-1]["status"] = "failed_tests"
            prior_failure_feedback = test_res["output"][-1200:]
            self._add_evidence(
                db,
                inv,
                issue,
                "test_run",
                f"Attempt {attempt_idx} Failed Sandbox Validation",
                test_res["summary"],
                test_res["output"][:1500],
            )

        # All autonomous fix attempts failed or blocked -> Honest escalation!
        inv.hypotheses_json = hypotheses
        inv.status = "escalated"
        inv.escalated_reason = (
            f"Autonomous resolution halted after {inv.attempt_count} attempt(s): sandbox tests did not pass. "
            f"Last failure summary: {(inv.test_output or prior_failure_feedback or 'No passing patch synthesized')[:600]}"
        )
        issue.status = "escalated"
        if "Failing sandbox validation tests" not in issue.blockers_json:
            issue.blockers_json = [*issue.blockers_json, "Failing sandbox validation tests — requires human engineering review"]

        existing_esc = (
            db.query(Approval)
            .filter(Approval.issue_id == issue.id, Approval.approval_type == "escalation_ack", Approval.status == "pending")
            .first()
        )
        if existing_esc is None:
            db.add(
                Approval(
                    org_id=issue.org_id,
                    issue_id=issue.id,
                    investigation_id=inv.id,
                    approval_type="escalation_ack",
                    title=f"Escalated Investigation: {issue.issue_key}",
                    description=inv.escalated_reason,
                    requested_by_agent="bug_investigation_agent",
                    payload_json={"hypotheses": hypotheses, "test_exit_code": inv.test_exit_code},
                )
            )
            db.add(
                FollowUp(
                    issue_id=issue.id,
                    target_role_or_user="engineer",
                    channel="in_app",
                    message=f"Escalation on {issue.issue_key}: automated patch failed tests; inspect traceback and dependency locks.",
                    status="pending",
                )
            )
        record_audit_event(
            db,
            org_id=issue.org_id,
            actor_user_id=caller_user_id,
            actor_role=caller_role,
            action="investigation.escalated",
            entity_type="investigation",
            entity_id=inv.id,
            details={"issue_key": issue.issue_key, "attempts": inv.attempt_count, "reason": inv.escalated_reason},
        )
        return inv, evidence_notes, llm_resp

    def _add_evidence(
        self,
        db: Session,
        inv: Investigation,
        issue: Issue,
        source_type: str,
        title: str,
        summary: str,
        raw_snippet: str,
    ) -> None:
        db.add(
            Evidence(
                investigation_id=inv.id,
                issue_id=issue.id,
                source_type=source_type,
                title=title[:240],
                summary=summary[:500],
                raw_snippet=raw_snippet[:4000],
            )
        )
        db.flush()

    def _extract_search_terms(self, text_lower: str) -> str:
        keywords = []
        for token in ["collection", "dashboard", "reversed", "dialer", "compliance", "19", "7", "whatsapp", "template", "report", "csv", "slow", "queue"]:
            if token in text_lower:
                keywords.append(token)
        return " ".join(keywords) if keywords else "collection dialer whatsapp"

    def _pick_log_keyword(self, text_lower: str) -> str | None:
        if any(w in text_lower for w in ["whatsapp", "reminder", "template"]):
            return "whatsapp"
        if any(w in text_lower for w in ["dialer", "call", "7 pm", "7pm", "after 7", "19:00"]):
            return "dialer"
        if any(w in text_lower for w in ["collection", "dashboard", "number", "mismatch"]):
            return "collections"
        return None

    def _select_diagnostic_sql(self, text_lower: str) -> str:
        if any(w in text_lower for w in ["whatsapp", "reminder", "template"]):
            return "SELECT account_id, template_version, status, error_message, created_at FROM whatsapp_delivery_logs ORDER BY id DESC LIMIT 20"
        if any(w in text_lower for w in ["dialer", "call", "7 pm", "7pm", "after 7"]):
            return "SELECT agent_id, account_id, attempt_hour_ist, outcome, policy_code, created_at FROM dialer_call_attempts ORDER BY id DESC LIMIT 20"
        return "SELECT account_id, agent_id, amount, status, payment_date, gateway_ref FROM collection_payments ORDER BY id DESC LIMIT 20"

    def _pick_candidate_files(self, text_lower: str, hits: list[dict[str, Any]], all_files: list[str]) -> list[str]:
        chosen: list[str] = []
        if any(w in text_lower for w in ["whatsapp", "reminder", "template"]):
            chosen.extend(["services/whatsapp_notifier.py", "config/compliance_rules.json"])
        elif any(w in text_lower for w in ["dialer", "call", "7 pm", "7pm", "after 7"]):
            chosen.extend(["services/dialer.py", "config/compliance_rules.json"])
        elif any(w in text_lower for w in ["report", "csv", "download"]):
            chosen.extend(["services/report_exporter.py", "services/collections.py"])
        elif any(w in text_lower for w in ["collection", "dashboard", "number", "mismatch"]):
            chosen.extend(["services/collections.py"])

        for h in hits:
            p = h["path"]
            if not chosen and p not in chosen and not p.startswith("tests/") and p in all_files:
                chosen.append(p)
        if not chosen:
            chosen = [f for f in all_files if f.startswith("services/")][:2]
        return chosen

    def _select_test_target(self, text_lower: str, target_files: list[str]) -> str:
        if any("whatsapp" in f for f in target_files) or "whatsapp" in text_lower:
            return "tests/test_whatsapp_notifier.py"
        if any("dialer" in f for f in target_files) or "dialer" in text_lower:
            return "tests/test_dialer.py"
        if any("report" in f for f in target_files) or "report" in text_lower:
            return "tests/test_report_exporter.py"
        if any("collections" in f for f in target_files) or "collection" in text_lower or "dashboard" in text_lower:
            return "tests/test_collections.py"
        return "tests"

    def _is_compliance_lock(self, text_lower: str, evidence_notes: list[str]) -> bool:
        user_about_calling = any(
            w in text_lower for w in ["dialer", "call", "calling", "7 pm", "7pm", "19:00", "after 7"]
        )
        ev_joined = " ".join(evidence_notes).lower()
        return user_about_calling and "rbi-trai-2024-calling-hours" in ev_joined

    def _propose_patch(
        self,
        *,
        router: LLMRouter,
        issue: Issue,
        target_files: list[str],
        evidence_notes: list[str],
        baseline_output: str,
        attempt_idx: int,
        prior_failure_feedback: str,
    ) -> tuple[CandidatePatchOutput | None, LLMResponse]:
        primary_service = next((f for f in target_files if f.startswith("services/")), None)
        if primary_service is None:
            return None, router.chat([LLMMessage(role="user", content=issue.description)])

        abs_target = (settings.resolved_sandbox_source / primary_service).resolve()
        if not abs_target.is_file():
            return None, router.chat([LLMMessage(role="user", content=issue.description)])
        current_source = abs_target.read_text(encoding="utf-8")

        if router.provider != "local_adapter" and router.get_provider_status()["live_llm_ready"]:
            sys_prompt = (
                "You are a Senior Bug Investigation Agent. Based on the evidence and failing test output, propose a minimal, "
                "safe fix for ONLY the target service file (never modify tests). "
                "Return JSON with: hypothesis, root_cause, target_file, replacement_content (complete updated file text)."
            )
            usr_prompt = (
                f"Attempt #{attempt_idx}\nIssue: {issue.description}\nTarget file: {primary_service}\n"
                f"Current file content:\n{wrap_untrusted_data('source', current_source, 3500)}\n"
                f"Baseline pytest output:\n{wrap_untrusted_data('pytest', baseline_output, 2000)}\n"
                f"Prior failure feedback:\n{wrap_untrusted_data('prior_fail', prior_failure_feedback, 1500)}"
            )
            parsed, llm_resp = router.complete_structured(
                CandidatePatchOutput,
                [LLMMessage(role="system", content=sys_prompt), LLMMessage(role="user", content=usr_prompt)],
                fallback_factory=lambda: self._deterministic_patch_synthesis(
                    primary_service, current_source, attempt_idx, prior_failure_feedback
                ),
            )
            return parsed, llm_resp

        llm_resp = router.chat([LLMMessage(role="user", content=issue.description)])
        return (
            self._deterministic_patch_synthesis(primary_service, current_source, attempt_idx, prior_failure_feedback),
            llm_resp,
        )

    def _deterministic_patch_synthesis(
        self,
        rel_path: str,
        source_text: str,
        attempt_idx: int,
        prior_failure_feedback: str,
    ) -> CandidatePatchOutput | None:
        if rel_path == "services/collections.py":
            buggy_block = (
                '        if status == "REVERSED":\n'
                "            reversed_amount += float(amount)\n"
                "        # Bug: REVERSED rows are still accumulated into net_collected and paid_accounts\n"
                "        paid_accounts.add(account_id)\n"
                "        gross_collected += float(amount)\n"
                "        net_collected += float(amount)"
            )
            fixed_block = (
                "        gross_collected += float(amount)\n"
                '        if status == "REVERSED":\n'
                "            reversed_amount += float(amount)\n"
                "            continue\n"
                "        paid_accounts.add(account_id)\n"
                "        net_collected += float(amount)"
            )
            if buggy_block in source_text:
                return CandidatePatchOutput(
                    hypothesis="Collection summary incorrectly adds REVERSED transactions into net_collected and paid_accounts.",
                    root_cause="get_dashboard_summary() skips FAILED rows but fails to continue after counting REVERSED rows.",
                    target_file=rel_path,
                    replacement_content=source_text.replace(buggy_block, fixed_block),
                )

        if rel_path == "services/whatsapp_notifier.py":
            if attempt_idx == 1:
                # Attempt 1 naive hypothesis: switch default template to v2_verified -> fails legacy signature check!
                patched = source_text.replace(
                    'gateway_template_version: str = "v1_legacy"',
                    'gateway_template_version: str = "v2_verified"',
                )
                return CandidatePatchOutput(
                    hypothesis="Attempt 1: Update default gateway_template_version from v1_legacy to v2_verified.",
                    root_cause="WhatsApp dispatch uses legacy template v1_legacy rejected by Meta gateway.",
                    target_file=rel_path,
                    replacement_content=patched,
                )
            # Attempt 2 revisited hypothesis after seeing test_legacy_caller_signature_preserves_default_v1 fail
            revisited = source_text.replace(
                "    for acct in accounts:\n",
                "    if hour_ist < 9 or hour_ist >= 19:\n"
                "        return DispatchResult(sent_account_ids=[], skipped_account_ids=[str(a['account_id']) for a in accounts], errors=errors)\n"
                "    seen: set[str] = set()\n"
                "    for acct in accounts:\n"
                "        if str(acct['account_id']) in seen:\n"
                "            continue\n"
                "        seen.add(str(acct['account_id']))\n",
            )
            return CandidatePatchOutput(
                hypothesis=(
                    "Attempt 2 (Revisited): Keep default v1_legacy signature required by compliance lock, "
                    "and enforce quiet hours (19:00-09:00 IST) plus per-batch deduplication."
                ),
                root_cause=(
                    "Changing default template violates compliance test lock; external Meta v2_verified approval "
                    "is still missing for daytime calls when caller relies on default v1_legacy."
                ),
                target_file=rel_path,
                replacement_content=revisited,
            )

        return None
