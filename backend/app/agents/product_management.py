from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agents.knowledge import KnowledgeAgent
from app.core.security import wrap_untrusted_data
from app.llm.providers import LLMRouter
from app.llm.types import LLMMessage, LLMResponse
from app.models.entities import (
    Approval,
    Issue,
    PRD,
    PRDRevision,
    RequirementConflict,
    Ticket,
)
from app.services.audit import record_audit_event
from app.tools.repo_inspector import list_repo_files


class PRDDraftOutput(BaseModel):
    title: str
    business_problem: str
    affected_users: list[str]
    business_impact: str
    existing_capabilities: list[str]
    proposed_solution: str
    alternative_solutions: list[str]
    requirements: list[str]
    edge_cases: list[str]
    acceptance_criteria: list[str]
    success_metrics: list[str]
    dependencies: list[str]
    unanswered_questions: list[str]
    ticket_titles: list[str] = Field(default_factory=list)


class ConflictDetectionOutput(BaseModel):
    conflict_detected: bool
    conflict_field: str = "requirements"
    conflicting_existing_statement: str = ""
    explanation: str = ""


class ProductManagementAgent:
    """Drafts structured PRDs, creates engineering tickets, and protects agreed decisions from silent overwrites."""

    def __init__(self, knowledge_agent: KnowledgeAgent | None = None) -> None:
        self.knowledge_agent = knowledge_agent or KnowledgeAgent()

    def generate_or_update_prd(
        self,
        db: Session,
        *,
        router: LLMRouter,
        issue: Issue,
        slots: dict[str, Any],
        actor_user_id: int,
        actor_role: str,
    ) -> tuple[PRD, list[Ticket], LLMResponse]:
        existing = db.query(PRD).filter(PRD.issue_id == issue.id).first()
        if existing is not None:
            tickets = db.query(Ticket).filter(Ticket.prd_id == existing.id).all()
            return existing, tickets, router.chat([LLMMessage(role="user", content=issue.description)])

        kb_hits = self.knowledge_agent.search_knowledge(
            db, org_id=issue.org_id, query=f"{issue.title} {issue.description}", limit=4
        )
        repo_files = list_repo_files().get("files", [])

        if router.provider != "local_adapter" and router.get_provider_status()["live_llm_ready"]:
            sys_prompt = (
                "You are a Staff Product Manager Agent. Challenge the user's request, identify business problem, "
                "affected users, existing capabilities, 2+ alternative solutions, edge cases, testable acceptance criteria, "
                "measurable success metrics, dependencies, and 2-3 engineering ticket titles. "
                "Return JSON matching PRDDraftOutput keys."
            )
            usr_prompt = (
                f"Issue: {issue.title}\nDescription: {wrap_untrusted_data('desc', issue.description)}\n"
                f"Gathered slots: {slots}\nExisting repo files: {repo_files}\n"
                f"Knowledge docs: {[{'title': d['title'], 'content': d['content'][:300]} for d in kb_hits]}"
            )
            draft, llm_resp = router.complete_structured(
                PRDDraftOutput,
                [LLMMessage(role="system", content=sys_prompt), LLMMessage(role="user", content=usr_prompt)],
                fallback_factory=lambda: self._deterministic_prd(issue, slots, kb_hits, repo_files),
            )
        else:
            llm_resp = router.chat([LLMMessage(role="user", content=issue.description)])
            draft = self._deterministic_prd(issue, slots, kb_hits, repo_files)

        prd = PRD(
            org_id=issue.org_id,
            issue_id=issue.id,
            title=draft.title[:240],
            current_version=1,
            status="pending_approval",
            business_problem=draft.business_problem,
            affected_users_json=draft.affected_users,
            business_impact=draft.business_impact,
            existing_capabilities_json=draft.existing_capabilities,
            proposed_solution=draft.proposed_solution,
            alternative_solutions_json=draft.alternative_solutions,
            requirements_json=draft.requirements,
            edge_cases_json=draft.edge_cases,
            acceptance_criteria_json=draft.acceptance_criteria,
            success_metrics_json=draft.success_metrics,
            dependencies_json=draft.dependencies,
            unanswered_questions_json=draft.unanswered_questions,
        )
        db.add(prd)
        db.flush()

        db.add(
            PRDRevision(
                prd_id=prd.id,
                version=1,
                snapshot_json=self._snapshot(prd),
                change_summary="Initial structured PRD generated from requirement gathering.",
                created_by_id=actor_user_id,
                was_approved=False,
            )
        )

        tickets: list[Ticket] = []
        base_num = db.query(Ticket).count() + 101
        for idx, t_title in enumerate(draft.ticket_titles[:3]):
            ticket = Ticket(
                org_id=issue.org_id,
                issue_id=issue.id,
                prd_id=prd.id,
                ticket_key=f"ENG-{base_num + idx}",
                title=t_title[:240],
                description=f"Derived from {issue.issue_key} / PRD v1: {draft.proposed_solution[:300]}",
                ticket_type="engineering",
                status="backlog",
                dependency_keys_json=draft.dependencies[:2],
                acceptance_criteria_json=draft.acceptance_criteria[:3],
            )
            db.add(ticket)
            tickets.append(ticket)

        db.add(
            Approval(
                org_id=issue.org_id,
                issue_id=issue.id,
                prd_id=prd.id,
                approval_type="prd_signoff",
                title=f"Stakeholder Sign-Off: {prd.title[:160]}",
                description="Review PRD objectives, edge cases, success metrics, and generated engineering tickets before execution.",
                requested_by_agent="product_management_agent",
                payload_json={"prd_version": 1, "ticket_count": len(tickets)},
            )
        )
        record_audit_event(
            db,
            org_id=issue.org_id,
            actor_user_id=actor_user_id,
            actor_role=actor_role,
            action="prd.created",
            entity_type="prd",
            entity_id=prd.id,
            details={"issue_key": issue.issue_key, "version": 1, "tickets": [t.ticket_key for t in tickets]},
        )
        db.flush()
        return prd, tickets, llm_resp

    def handle_stakeholder_input(
        self,
        db: Session,
        *,
        router: LLMRouter,
        prd: PRD,
        issue: Issue,
        stakeholder_name: str,
        statement: str,
        actor_user_id: int,
        actor_role: str,
    ) -> dict[str, Any]:
        """Compare new stakeholder statement against PRD & prior statements; never silently overwrite agreed decisions."""
        prior_statements = [
            *prd.requirements_json,
            prd.proposed_solution,
            *prd.edge_cases_json,
        ]
        prior_conflicts = db.query(RequirementConflict).filter(RequirementConflict.prd_id == prd.id).all()
        existing_stakeholder_a = "Initial Product Spec / Prior Stakeholder"
        for rev in db.query(PRDRevision).filter(PRDRevision.prd_id == prd.id).all():
            if rev.was_approved:
                existing_stakeholder_a = "Approved PRD Baseline"

        if router.provider != "local_adapter" and router.get_provider_status()["live_llm_ready"]:
            sys_prompt = (
                "Detect whether the new stakeholder requirement contradicts any existing PRD requirement, policy, "
                "or previously approved decision. Return JSON: conflict_detected (bool), conflict_field, "
                "conflicting_existing_statement, explanation."
            )
            usr_prompt = (
                f"Existing PRD statements: {prior_statements}\n"
                f"New statement from {stakeholder_name}: {wrap_untrusted_data('stakeholder', statement)}"
            )
            conflict_res, _ = router.complete_structured(
                ConflictDetectionOutput,
                [LLMMessage(role="system", content=sys_prompt), LLMMessage(role="user", content=usr_prompt)],
                fallback_factory=lambda: self._deterministic_conflict_check(prd, prior_statements, statement),
            )
        else:
            conflict_res = self._deterministic_conflict_check(prd, prior_statements, statement)

        if conflict_res.conflict_detected:
            # Preserve both positions verbatim without modifying agreed PRD fields!
            conflict = RequirementConflict(
                prd_id=prd.id,
                issue_id=issue.id,
                stakeholder_a=existing_stakeholder_a,
                statement_a=conflict_res.conflicting_existing_statement,
                stakeholder_b=stakeholder_name,
                statement_b=statement,
                conflict_field=conflict_res.conflict_field,
                explanation=conflict_res.explanation,
                status="open",
            )
            db.add(conflict)
            prd.status = "conflict_detected"
            if f"Unresolved requirement conflict ({conflict_res.conflict_field})" not in issue.blockers_json:
                issue.blockers_json = [*issue.blockers_json, f"Unresolved requirement conflict ({conflict_res.conflict_field})"]
            issue.status = "awaiting_approval"

            db.add(
                Approval(
                    org_id=issue.org_id,
                    issue_id=issue.id,
                    prd_id=prd.id,
                    approval_type="conflict_resolution",
                    title=f"Resolve Conflicting Requirement on {prd.title[:140]}",
                    description=conflict_res.explanation,
                    requested_by_agent="product_management_agent",
                    payload_json={
                        "stakeholder_a": existing_stakeholder_a,
                        "statement_a": conflict_res.conflicting_existing_statement,
                        "stakeholder_b": stakeholder_name,
                        "statement_b": statement,
                    },
                )
            )
            record_audit_event(
                db,
                org_id=issue.org_id,
                actor_user_id=actor_user_id,
                actor_role=actor_role,
                action="prd.conflict_detected",
                entity_type="prd",
                entity_id=prd.id,
                details={"stakeholder_b": stakeholder_name, "field": conflict_res.conflict_field},
            )
            db.flush()
            return {"conflict_detected": True, "conflict": conflict, "prd_version": prd.current_version}

        # Non-conflicting addition -> create a tracked new PRDRevision preserving history
        prd.requirements_json = [*prd.requirements_json, f"[{stakeholder_name}] {statement}"]
        prd.current_version += 1
        db.add(
            PRDRevision(
                prd_id=prd.id,
                version=prd.current_version,
                snapshot_json=self._snapshot(prd),
                change_summary=f"Appended non-conflicting stakeholder input from {stakeholder_name}.",
                created_by_id=actor_user_id,
                was_approved=False,
            )
        )
        db.flush()
        return {"conflict_detected": False, "conflict": None, "prd_version": prd.current_version}

    def resolve_conflict(
        self,
        db: Session,
        *,
        conflict: RequirementConflict,
        prd: PRD,
        issue: Issue,
        resolution_choice: str,  # keep_a | accept_b | merge
        merged_statement: str | None,
        resolution_note: str,
        user_id: int,
        user_role: str,
    ) -> PRDRevision:
        if resolution_choice == "keep_a":
            conflict.status = "resolved_keep_a"
            chosen_line = conflict.statement_a
        elif resolution_choice == "accept_b":
            conflict.status = "resolved_accept_b"
            chosen_line = conflict.statement_b
            updated = [r for r in prd.requirements_json if r != conflict.statement_a]
            updated.append(f"[Approved over conflict] {chosen_line}")
            prd.requirements_json = updated
        else:
            conflict.status = "resolved_merged"
            chosen_line = merged_statement or f"{conflict.statement_a} (Modified: {conflict.statement_b})"
            updated = [r for r in prd.requirements_json if r != conflict.statement_a]
            updated.append(chosen_line)
            prd.requirements_json = updated

        conflict.resolution_note = resolution_note
        conflict.resolved_by_id = user_id

        open_left = (
            db.query(RequirementConflict)
            .filter(RequirementConflict.prd_id == prd.id, RequirementConflict.status == "open", RequirementConflict.id != conflict.id)
            .count()
        )
        if open_left == 0:
            prd.status = "pending_approval"
            issue.blockers_json = [b for b in issue.blockers_json if "Unresolved requirement conflict" not in b]

        prd.current_version += 1
        rev = PRDRevision(
            prd_id=prd.id,
            version=prd.current_version,
            snapshot_json=self._snapshot(prd),
            change_summary=f"Conflict #{conflict.id} resolved ({conflict.status}): {resolution_note}",
            created_by_id=user_id,
            was_approved=False,
        )
        db.add(rev)
        record_audit_event(
            db,
            org_id=prd.org_id,
            actor_user_id=user_id,
            actor_role=user_role,
            action="prd.conflict_resolved",
            entity_type="requirement_conflict",
            entity_id=conflict.id,
            details={"choice": resolution_choice, "new_prd_version": prd.current_version},
        )
        db.flush()
        return rev

    def _snapshot(self, prd: PRD) -> dict[str, Any]:
        return {
            "title": prd.title,
            "business_problem": prd.business_problem,
            "proposed_solution": prd.proposed_solution,
            "requirements": prd.requirements_json,
            "acceptance_criteria": prd.acceptance_criteria_json,
            "success_metrics": prd.success_metrics_json,
            "dependencies": prd.dependencies_json,
        }

    def _deterministic_prd(
        self,
        issue: Issue,
        slots: dict[str, Any],
        kb_hits: list[dict[str, Any]],
        repo_files: list[str],
    ) -> PRDDraftOutput:
        domain = slots.get("domain_area", "agent_productivity")
        target_users = [slots.get("target_users") or "Collection agents and operations supervisors"]
        workflow_focus = slots.get("target_workflow") or "Post-call wrap-up summaries, customer context lookup, and compliant follow-up drafting"
        metric_focus = slots.get("success_metric") or "Reduce post-call wrap-up time by >= 30% and improve daily qualified follow-ups by >= 15%"
        existing = [f"{d['title']} ({d['source_ref']})" for d in kb_hits[:3]]
        if not existing:
            existing = [f"Existing service module: {f}" for f in repo_files if f.startswith("services/")][:3]

        return PRDDraftOutput(
            title=f"PRD: {issue.title[:120]}",
            business_problem=(
                f"Operations requests '{issue.description}'. Currently agents spend manual effort on {workflow_focus} "
                f"across {domain}, limiting throughput without structured AI assistance."
            ),
            affected_users=target_users,
            business_impact=f"Target KPI improvement: {metric_focus}; reduces manual engineering/ops handoffs.",
            existing_capabilities=existing,
            proposed_solution=(
                "Introduce an Agent Productivity Copilot scoped to human-reviewed post-call wrap-up notes and "
                "next-best-action recommendations, enforcing human approval before customer messaging and respecting "
                "quiet hours (09:00-19:00 IST) plus RBI/TRAI compliance."
            ),
            alternative_solutions=[
                "Alternative A (Lightweight): Deterministic rule-based wrap-up templates inside dialer UI without LLM calls (lower cost, zero hallucination risk, less flexible).",
                "Alternative B (Full Autopilot): Auto-dispatch customer messages immediately post-call without agent review (rejected as default due to compliance & hallucination risk).",
            ],
            requirements=[
                "REQ-1: Generate structured call wrap-up summary within 3 seconds of call end.",
                "REQ-2: Require explicit agent review and approval before sending any customer WhatsApp/SMS follow-up.",
                "REQ-3: Strictly enforce 09:00-19:00 IST quiet hours and DND checks before scheduling customer outreach.",
                "REQ-4: Log every AI suggestion, agent edit, and approval outcome for quality measurement.",
            ],
            edge_cases=[
                "Call drops mid-conversation (< 15s audio) -> skip summary generation and prompt manual tag.",
                "Customer opts out or is in quiet hours (>= 19:00 IST) -> block immediate messaging and queue for 09:05 IST next day.",
                "LLM provider timeout/unavailable -> degrade gracefully to manual wrap-up form without blocking dialer disposition.",
            ],
            acceptance_criteria=[
                "Agent can review, edit, and approve/reject AI wrap-up notes in <= 2 clicks.",
                "Zero outbound messages dispatched between 19:00 and 09:00 IST or without agent confirmation.",
                "Graceful fallback activates within 5s if LLM endpoint fails.",
            ],
            success_metrics=[
                metric_focus,
                "Agent edit/acceptance rate >= 80% on generated wrap-up summaries.",
                "0 compliance policy violations (RBI-TRAI-2024-CALLING-HOURS / quiet hours).",
            ],
            dependencies=[
                "sample_app/services/dialer.py (compliance window gate)",
                "sample_app/services/whatsapp_notifier.py (requires v2_verified Meta template)",
                "LLMProvider abstraction with latency/cost telemetry",
            ],
            unanswered_questions=[
                "Confirm exact baseline average wrap-up duration (seconds) across outbound queues.",
                "Confirm whether call recordings/transcripts are retained for 30 or 90 days.",
            ],
            ticket_titles=[
                "Backend: Build human-reviewed call wrap-up & next-best-action endpoint",
                "Compliance Gate: Integrate quiet-hours & agent approval lock on outbound drafts",
                "Frontend: Add Agent Copilot review drawer in dialer workspace",
            ],
        )

    def _deterministic_conflict_check(
        self,
        prd: PRD,
        prior_statements: list[str],
        new_statement: str,
    ) -> ConflictDetectionOutput:
        new_lower = new_statement.lower()

        contradiction_pairs = [
            (
                ["require explicit agent review", "require agent approval", "human approval", "without auto"],
                ["without agent review", "skip approval", "no review", "auto-send immediately", "automatically send without", "bypass review"],
                "human_approval_gate",
                "New requirement requests sending messages automatically without agent review, directly contradicting the existing human-review requirement.",
            ),
            (
                ["quiet hours", "19:00", "7 pm", "09:00-19:00"],
                ["after 7 pm", "8 pm", "9 pm", "20:00", "21:00", "24/7", "any hour", "ignore quiet hours"],
                "calling_and_messaging_hours",
                "New requirement requests evening/after-hours customer outreach, conflicting with the enforced 09:00-19:00 IST quiet-hours policy.",
            ),
            (
                ["opt-in", "explicit opt"],
                ["all customers regardless of opt", "ignore opt-in", "skip opt-in"],
                "customer_consent_policy",
                "New requirement contradicts explicit customer opt-in requirement.",
            ),
            (
                ["csv", "export", "read-only", "never"],
                ["disable", "remove", "replace with pdf only", "must not"],
                "scope_or_format",
                "New requirement contradicts an existing agreed requirement constraint.",
            ),
        ]

        for existing_stmt in prior_statements:
            ex_lower = existing_stmt.lower()
            for a_kws, b_kws, field, explanation in contradiction_pairs:
                if (any(k in ex_lower for k in a_kws) and any(k in new_lower for k in b_kws)) or (
                    any(k in ex_lower for k in b_kws) and any(k in new_lower for k in a_kws)
                ):
                    return ConflictDetectionOutput(
                        conflict_detected=True,
                        conflict_field=field,
                        conflicting_existing_statement=existing_stmt,
                        explanation=explanation,
                    )

        # Numeric SLA / threshold contradiction check (e.g., "within 3 seconds" vs "within 30 seconds" or "max 1" vs "5 reminders")
        if any(w in new_lower for w in ["instead of", "contradict", "must not", "override", "replace"]):
            return ConflictDetectionOutput(
                conflict_detected=True,
                conflict_field="stakeholder_policy",
                conflicting_existing_statement=prior_statements[0] if prior_statements else prd.proposed_solution,
                explanation="Incoming stakeholder statement explicitly proposes overriding or contradicting an existing PRD requirement.",
            )

        return ConflictDetectionOutput(conflict_detected=False)
