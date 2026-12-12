from __future__ import annotations

import time
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.agents.bug_investigation import BugInvestigationAgent
from app.agents.classification import ClassificationAgent
from app.agents.knowledge import KnowledgeAgent
from app.agents.ownership import OwnershipAgent
from app.agents.product_management import ProductManagementAgent
from app.agents.requirement_gathering import RequirementGatheringAgent
from app.core.security import detect_prompt_injection
from app.llm.providers import LLMRouter
from app.models.entities import (
    AgentExecution,
    Conversation,
    Evidence,
    Issue,
    Message,
    PRD,
    RequirementState,
    User,
)
from app.services.audit import record_audit_event


class AgentOrchestrator:
    """Coordinates requirement gathering, classification, investigation, PRD drafting, and ownership."""

    def __init__(self) -> None:
        self.knowledge_agent = KnowledgeAgent()
        self.req_agent = RequirementGatheringAgent()
        self.cls_agent = ClassificationAgent(self.knowledge_agent)
        self.bug_agent = BugInvestigationAgent()
        self.pm_agent = ProductManagementAgent(self.knowledge_agent)
        self.ownership_agent = OwnershipAgent(self.knowledge_agent)

    def process_turn(
        self,
        db: Session,
        *,
        conversation: Conversation,
        user: User,
        content: str,
        stakeholder_name: Optional[str] = None,
        failure_injection_mode: Optional[str] = None,
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        router = LLMRouter.from_db(db, conversation.org_id)
        role_name = user.role.name

        # Security check for prompt injection markers in untrusted user input
        injection_hits = detect_prompt_injection(content)
        if injection_hits:
            record_audit_event(
                db,
                org_id=conversation.org_id,
                actor_user_id=user.id,
                actor_role=role_name,
                action="security.prompt_injection_flagged",
                entity_type="conversation",
                entity_id=conversation.id,
                details={"patterns": injection_hits},
            )

        is_stakeholder_msg = bool(stakeholder_name and stakeholder_name.strip())
        user_msg = Message(
            conversation_id=conversation.id,
            sender_role="stakeholder" if is_stakeholder_msg else "user",
            author_name=stakeholder_name.strip() if is_stakeholder_msg else user.full_name,
            content=content.strip(),
            metadata_json={"injection_warnings": injection_hits},
        )
        db.add(user_msg)
        db.flush()

        req_state = (
            db.query(RequirementState)
            .filter(RequirementState.conversation_id == conversation.id)
            .first()
        )
        if req_state is None:
            req_state = RequirementState(conversation_id=conversation.id)
            db.add(req_state)
            db.flush()

        linked_issue = (
            db.query(Issue).filter(Issue.conversation_id == conversation.id).order_by(Issue.id.desc()).first()
        )
        if linked_issue and failure_injection_mode:
            linked_issue.failure_injection_mode = failure_injection_mode

        # If a PRD already exists for this issue and a stakeholder (or follow-up) supplies new requirement input,
        # run conflict detection rather than silently overwriting the PRD!
        if linked_issue is not None:
            existing_prd = db.query(PRD).filter(PRD.issue_id == linked_issue.id).first()
            if existing_prd is not None and (
                is_stakeholder_msg
                or any(
                    kw in content.lower()
                    for kw in ["without review", "after 7 pm", "8 pm", "9 pm", "override", "instead of", "contradict", "must not", "requirement:"]
                )
            ):
                conflict_out = self.pm_agent.handle_stakeholder_input(
                    db,
                    router=router,
                    prd=existing_prd,
                    issue=linked_issue,
                    stakeholder_name=stakeholder_name or user.full_name,
                    statement=content.strip(),
                    actor_user_id=user.id,
                    actor_role=role_name,
                )
                if conflict_out["conflict_detected"]:
                    c = conflict_out["conflict"]
                    reply_text = (
                        f"Conflict detected on PRD v{existing_prd.current_version} ({existing_prd.title}). "
                        f"I preserved both positions without modifying agreed requirements:\n"
                        f"- **{c.stakeholder_a}**: \"{c.statement_a}\"\n"
                        f"- **{c.stakeholder_b}**: \"{c.statement_b}\"\n\n"
                        f"Reason: {c.explanation}\n"
                        f"Please resolve this conflict explicitly in the Product Requirements view before advancing."
                    )
                else:
                    reply_text = (
                        f"Added non-conflicting input from {stakeholder_name or user.full_name} to PRD "
                        f"(now at v{conflict_out['prd_version']})."
                    )
                assistant_msg = self._save_assistant_message(
                    db,
                    conversation=conversation,
                    content=reply_text,
                    metadata={
                        "agent": "product_management_agent",
                        "prd_id": existing_prd.id,
                        "conflict_detected": conflict_out["conflict_detected"],
                    },
                )
                db.commit()
                return self._build_turn_payload(conversation, assistant_msg, req_state, linked_issue)

            # Check if requester reports resolution failed after issue was marked resolved
            if linked_issue.status == "resolved" and any(
                w in content.lower() for w in ["still broken", "not fixed", "reopen", "still failing", "persists"]
            ):
                self.ownership_agent.validate_resolution(
                    db,
                    issue=linked_issue,
                    validation_passed=False,
                    validation_note=content.strip(),
                    actor_user_id=user.id,
                    actor_role=role_name,
                )
                assistant_msg = self._save_assistant_message(
                    db,
                    conversation=conversation,
                    content=f"Issue {linked_issue.issue_key} has been reopened and routed back to engineering with your note.",
                    metadata={"agent": "ownership_agent", "issue_status": linked_issue.status},
                )
                db.commit()
                return self._build_turn_payload(conversation, assistant_msg, req_state, linked_issue)

        history = [
            {"sender_role": m.sender_role, "content": m.content}
            for m in db.query(Message).filter(Message.conversation_id == conversation.id).order_by(Message.id).all()
        ]

        # Step 1: Requirement Gathering Agent
        req_out, req_llm_resp = self.req_agent.analyze_turn(
            router=router,
            messages_history=history,
            existing_slots=req_state.structured_slots_json,
            answered_questions=req_state.answered_questions_json,
            already_challenged=req_state.assumptions_challenged_json,
        )

        merged_slots = {**req_state.structured_slots_json, **req_out.extracted_slots}
        asked_set = list(dict.fromkeys([*req_state.answered_questions_json, *req_out.followup_questions]))
        req_state.structured_slots_json = merged_slots
        req_state.missing_fields_json = req_out.missing_fields
        req_state.assumptions_challenged_json = req_out.assumptions_challenged
        req_state.completeness_score = req_out.completeness_score
        req_state.ready_for_routing = req_out.ready_for_routing
        if not req_out.ready_for_routing:
            req_state.answered_questions_json = asked_set

        self._record_agent_exec(
            db,
            conversation_id=conversation.id,
            issue_id=linked_issue.id if linked_issue else None,
            agent_name="requirement_gathering_agent",
            llm_resp=req_llm_resp,
            input_summary=content[:220],
            output_summary=f"completeness={req_out.completeness_score}, ready={req_out.ready_for_routing}",
        )

        if not req_out.ready_for_routing:
            conversation.workflow_stage = "gathering_context"
            conversation.active_agent = "requirement_gathering_agent"
            assistant_msg = self._save_assistant_message(
                db,
                conversation=conversation,
                content=req_out.assistant_reply,
                metadata={
                    "agent": "requirement_gathering_agent",
                    "completeness_score": req_out.completeness_score,
                    "missing_fields": req_out.missing_fields,
                    "used_fallback": req_llm_resp.used_fallback,
                    "provider": req_llm_resp.provider,
                },
            )
            db.commit()
            return self._build_turn_payload(conversation, assistant_msg, req_state, linked_issue)

        # Step 2: Ensure persistent Issue exists once ready for routing
        if linked_issue is None:
            next_num = db.query(Issue).count() + 101
            issue_key = f"RES-{next_num}"
            all_user_msgs = " ".join(m["content"] for m in history if m["sender_role"] in {"user", "stakeholder"})
            linked_issue = Issue(
                org_id=conversation.org_id,
                conversation_id=conversation.id,
                reporter_id=user.id,
                issue_key=issue_key,
                title=conversation.title[:220],
                description=all_user_msgs[:2000],
                current_type="unclassified",
                status="investigating" if req_out.likely_track == "bug_or_ops" else "gathering_context",
                priority="high" if any(w in all_user_msgs.lower() for w in ["urgent", "production", "incorrect", "not receiving"]) else "medium",
                failure_injection_mode=failure_injection_mode,
            )
            db.add(linked_issue)
            db.flush()
            req_state.issue_id = linked_issue.id
            record_audit_event(
                db,
                org_id=conversation.org_id,
                actor_user_id=user.id,
                actor_role=role_name,
                action="issue.created",
                entity_type="issue",
                entity_id=linked_issue.id,
                details={"issue_key": issue_key},
            )

        # Step 3: Initial Classification
        cls_row, _, cls_llm_resp = self.cls_agent.classify_issue(
            db,
            router=router,
            issue=linked_issue,
            slots=merged_slots,
            actor_user_id=user.id,
            actor_role=role_name,
        )
        self._record_agent_exec(
            db,
            conversation_id=conversation.id,
            issue_id=linked_issue.id,
            agent_name="classification_agent",
            llm_resp=cls_llm_resp,
            input_summary=linked_issue.title[:200],
            output_summary=f"category={cls_row.category} (conf={cls_row.confidence})",
        )

        # Step 4: Dynamic Routing by Classification
        if cls_row.category == "duplicate":
            conversation.workflow_stage = "duplicate_detected"
            conversation.active_agent = "knowledge_agent"
            linked_issue.status = "awaiting_approval"
            linked_issue.suggested_next_actions_json = [
                "Review linked existing issue in Knowledge Base",
                "Confirm duplicate link or override to investigate separately",
            ]
            reply = (
                f"Classified **{linked_issue.issue_key}** as **duplicate** (confidence {int(cls_row.confidence * 100)}%).\n\n"
                f"Rationale: {cls_row.rationale}\nEvidence: {', '.join(cls_row.evidence_json)}"
            )
            assistant_msg = self._save_assistant_message(
                db,
                conversation=conversation,
                content=reply,
                metadata={
                    "agent": "classification_agent",
                    "issue_key": linked_issue.issue_key,
                    "classification": cls_row.category,
                    "confidence": cls_row.confidence,
                },
            )
            db.commit()
            return self._build_turn_payload(conversation, assistant_msg, req_state, linked_issue)

        if cls_row.category in {"bug", "config_or_ops"}:
            conversation.workflow_stage = "investigating"
            conversation.active_agent = "bug_investigation_agent"
            linked_issue.status = "investigating"

            inv_exec = self._record_agent_exec(
                db,
                conversation_id=conversation.id,
                issue_id=linked_issue.id,
                agent_name="bug_investigation_agent",
                llm_resp=cls_llm_resp,
                input_summary=f"Investigating {linked_issue.issue_key}",
                output_summary="running",
            )
            inv, ev_notes, inv_llm_resp = self.bug_agent.investigate(
                db,
                router=router,
                issue=linked_issue,
                slots=merged_slots,
                caller_user_id=user.id,
                caller_role=role_name,
                agent_execution_id=inv_exec.id,
            )

            # Re-evaluate classification using uncovered evidence! (e.g., Scenario 3: bug -> config_or_ops)
            new_cls, was_reclassified, _ = self.cls_agent.classify_issue(
                db,
                router=router,
                issue=linked_issue,
                slots=merged_slots,
                investigation_evidence=[inv.root_cause or "", *ev_notes[:3]],
                actor_user_id=user.id,
                actor_role=role_name,
            )

            inv_exec.output_summary = f"status={inv.status}, attempts={inv.attempt_count}, reclassified={was_reclassified}"
            inv_exec.latency_ms = max(1, int((time.perf_counter() - t0) * 1000))

            if inv.status == "compliance_restricted":
                linked_issue.status = "awaiting_approval"
                conversation.workflow_stage = "compliance_review"
                linked_issue.suggested_next_actions_json = [
                    "Keep regulatory calling window active and notify operations team",
                    "Request Compliance Officer approval if a regional/timezone exception is required",
                ]
                reclass_note = (
                    f"Reclassified from **{cls_row.category}** to **{new_cls.category}** after inspecting source code and compliance logs.\n\n"
                    if was_reclassified
                    else f"Classified as **{new_cls.category}**.\n\n"
                )
                reply = (
                    f"Investigation complete for **{linked_issue.issue_key}**.\n\n"
                    f"{reclass_note}"
                    f"**Root Cause / Finding:** {inv.root_cause}\n"
                    f"**Sandbox Dialer Tests:** Exit code {inv.test_exit_code} (compliance checks pass).\n"
                    f"**Action Taken:** I did NOT disable the 7 PM restriction autonomously. An approval item has been queued in case Compliance wants to authorize an exception."
                )
            elif inv.status == "awaiting_approval":
                linked_issue.status = "awaiting_approval"
                conversation.workflow_stage = "awaiting_approval"
                linked_issue.suggested_next_actions_json = [
                    "Inspect unified diff and pytest pass output in Issue Investigation",
                    "Approve patch & create PR (Engineer/Admin)",
                    "Validate resolution with requester once merged",
                ]
                reply = (
                    f"Investigation complete for **{linked_issue.issue_key}** (classified as **{new_cls.category}**, confidence {int(new_cls.confidence * 100)}%).\n\n"
                    f"**Root Cause:** {inv.root_cause}\n"
                    f"**Target File:** `{inv.target_file}`\n"
                    f"**Sandbox Validation:** `{inv.test_command}` passed (exit code 0) on attempt {inv.attempt_count}.\n"
                    f"**Draft PR:** `{inv.pr_reference}` — awaiting human engineer approval before applying."
                )
            else:
                linked_issue.status = "escalated"
                conversation.workflow_stage = "escalated"
                linked_issue.suggested_next_actions_json = [
                    "Review failed sandbox attempts & tracebacks in Issue Investigation",
                    "Assign to Senior Engineer / Compliance for external dependency unlock",
                ]
                reply = (
                    f"Investigation for **{linked_issue.issue_key}** did **NOT** achieve a verified fix and has been **escalated**.\n\n"
                    f"**Attempts Run:** {inv.attempt_count}\n"
                    f"**Latest Root-Cause Finding:** {inv.root_cause or 'Unresolved defect'}\n"
                    f"**Escalation Reason:** {inv.escalated_reason}\n"
                    f"All test tracebacks and revisited hypotheses are saved in the Investigation view."
                )

            assistant_msg = self._save_assistant_message(
                db,
                conversation=conversation,
                content=reply,
                metadata={
                    "agent": "bug_investigation_agent",
                    "issue_key": linked_issue.issue_key,
                    "classification": new_cls.category,
                    "was_reclassified": was_reclassified,
                    "investigation_status": inv.status,
                    "test_exit_code": inv.test_exit_code,
                    "used_fallback": inv_llm_resp.used_fallback,
                    "provider": inv_llm_resp.provider,
                },
            )
            db.commit()
            return self._build_turn_payload(conversation, assistant_msg, req_state, linked_issue)

        # Product Management Track (new_feature / enhancement)
        conversation.workflow_stage = "prd_generated"
        conversation.active_agent = "product_management_agent"
        linked_issue.status = "awaiting_approval"
        prd, tickets, pm_llm_resp = self.pm_agent.generate_or_update_prd(
            db,
            router=router,
            issue=linked_issue,
            slots=merged_slots,
            actor_user_id=user.id,
            actor_role=role_name,
        )
        linked_issue.suggested_next_actions_json = [
            "Review generated PRD acceptance criteria & edge cases",
            "Test stakeholder conflict protection or approve PRD",
            "Move generated engineering tickets into sprint backlog",
        ]
        self._record_agent_exec(
            db,
            conversation_id=conversation.id,
            issue_id=linked_issue.id,
            agent_name="product_management_agent",
            llm_resp=pm_llm_resp,
            input_summary=linked_issue.title[:200],
            output_summary=f"PRD id={prd.id} v{prd.current_version}, tickets={len(tickets)}",
        )

        reply = (
            f"Classified **{linked_issue.issue_key}** as **{cls_row.category}** (confidence {int(cls_row.confidence * 100)}%) "
            f"and generated **{prd.title}** (v{prd.current_version}).\n\n"
            f"**Business Problem:** {prd.business_problem}\n"
            f"**Proposed Solution:** {prd.proposed_solution}\n"
            f"**Generated Engineering Tickets:** {', '.join(t.ticket_key for t in tickets)}\n\n"
            f"A stakeholder sign-off approval request is pending. You can also submit additional stakeholder inputs to test conflict detection."
        )
        assistant_msg = self._save_assistant_message(
            db,
            conversation=conversation,
            content=reply,
            metadata={
                "agent": "product_management_agent",
                "issue_key": linked_issue.issue_key,
                "classification": cls_row.category,
                "prd_id": prd.id,
                "ticket_keys": [t.ticket_key for t in tickets],
                "used_fallback": pm_llm_resp.used_fallback,
                "provider": pm_llm_resp.provider,
            },
        )
        db.commit()
        return self._build_turn_payload(conversation, assistant_msg, req_state, linked_issue)

    def _save_assistant_message(
        self,
        db: Session,
        *,
        conversation: Conversation,
        content: str,
        metadata: dict[str, Any],
    ) -> Message:
        msg = Message(
            conversation_id=conversation.id,
            sender_role="assistant",
            author_name="ResolveOps Agent",
            content=content,
            metadata_json=metadata,
        )
        db.add(msg)
        db.flush()
        return msg

    def _record_agent_exec(
        self,
        db: Session,
        *,
        conversation_id: int,
        issue_id: Optional[int],
        agent_name: str,
        llm_resp: Any,
        input_summary: str,
        output_summary: str,
    ) -> AgentExecution:
        exec_row = AgentExecution(
            conversation_id=conversation_id,
            issue_id=issue_id,
            agent_name=agent_name,
            provider=llm_resp.provider,
            model=llm_resp.model,
            status="completed" if not llm_resp.error else "fallback_used",
            input_summary=input_summary,
            output_summary=output_summary,
            prompt_tokens=llm_resp.prompt_tokens,
            completion_tokens=llm_resp.completion_tokens,
            estimated_cost_usd=llm_resp.estimated_cost_usd,
            latency_ms=llm_resp.latency_ms,
            error_message=llm_resp.error,
        )
        db.add(exec_row)
        db.flush()
        return exec_row

    def _build_turn_payload(
        self,
        conversation: Conversation,
        assistant_msg: Message,
        req_state: RequirementState,
        issue: Optional[Issue],
    ) -> dict[str, Any]:
        return {
            "conversation_id": conversation.id,
            "workflow_stage": conversation.workflow_stage,
            "active_agent": conversation.active_agent,
            "assistant_message": {
                "id": assistant_msg.id,
                "content": assistant_msg.content,
                "metadata": assistant_msg.metadata_json,
                "created_at": assistant_msg.created_at,
            },
            "requirement_state": {
                "structured_slots": req_state.structured_slots_json,
                "missing_fields": req_state.missing_fields_json,
                "assumptions_challenged": req_state.assumptions_challenged_json,
                "completeness_score": req_state.completeness_score,
                "ready_for_routing": req_state.ready_for_routing,
            },
            "issue_id": issue.id if issue else None,
            "issue_key": issue.issue_key if issue else None,
            "issue_status": issue.status if issue else None,
            "issue_type": issue.current_type if issue else None,
        }
