from __future__ import annotations

from typing import Optional

from sqlalchemy.orm import Session

from app.agents.knowledge import KnowledgeAgent
from app.models.entities import Approval, FollowUp, Investigation, Issue
from app.services.audit import record_audit_event

VALID_ISSUE_STATUSES = {
    "intake",
    "gathering_context",
    "investigating",
    "awaiting_approval",
    "in_progress",
    "validating",
    "resolved",
    "escalated",
    "reopened",
    "closed",
}


class OwnershipAgent:
    """Manages end-to-end issue lifecycle, blockers, follow-ups, validation, and reopening."""

    def __init__(self, knowledge_agent: KnowledgeAgent | None = None) -> None:
        self.knowledge_agent = knowledge_agent or KnowledgeAgent()

    def transition_issue_status(
        self,
        db: Session,
        *,
        issue: Issue,
        new_status: str,
        actor_user_id: Optional[int],
        actor_role: str,
        note: str = "",
    ) -> Issue:
        if new_status not in VALID_ISSUE_STATUSES:
            raise ValueError(f"Unsupported issue status '{new_status}'")
        old_status = issue.status
        issue.status = new_status
        if note and new_status == "resolved":
            issue.resolution_summary = note
        record_audit_event(
            db,
            org_id=issue.org_id,
            actor_user_id=actor_user_id,
            actor_role=actor_role,
            action="issue.status_changed",
            entity_type="issue",
            entity_id=issue.id,
            details={"from": old_status, "to": new_status, "note": note},
        )
        db.flush()
        return issue

    def create_followup(
        self,
        db: Session,
        *,
        issue: Issue,
        target_role_or_user: str,
        message: str,
        actor_user_id: Optional[int],
        actor_role: str,
    ) -> FollowUp:
        fu = FollowUp(
            issue_id=issue.id,
            target_role_or_user=target_role_or_user,
            channel="in_app",
            message=message,
            status="pending",
        )
        db.add(fu)
        record_audit_event(
            db,
            org_id=issue.org_id,
            actor_user_id=actor_user_id,
            actor_role=actor_role,
            action="followup.created",
            entity_type="issue",
            entity_id=issue.id,
            details={"target": target_role_or_user, "message": message[:200]},
        )
        db.flush()
        return fu

    def validate_resolution(
        self,
        db: Session,
        *,
        issue: Issue,
        validation_passed: bool,
        validation_note: str,
        actor_user_id: int,
        actor_role: str,
    ) -> Issue:
        if validation_passed:
            issue.status = "resolved"
            issue.resolution_summary = validation_note or "Validated with requester and automated tests."
            issue.blockers_json = []
            inv = db.query(Investigation).filter(Investigation.issue_id == issue.id).order_by(Investigation.id.desc()).first()
            if inv and inv.root_cause:
                self.knowledge_agent.record_resolution_knowledge(
                    db,
                    org_id=issue.org_id,
                    issue=issue,
                    root_cause=inv.root_cause,
                    resolution_summary=issue.resolution_summary,
                    source_ref=inv.pr_reference or f"issue:{issue.issue_key}",
                )
            record_audit_event(
                db,
                org_id=issue.org_id,
                actor_user_id=actor_user_id,
                actor_role=actor_role,
                action="issue.validated_resolved",
                entity_type="issue",
                entity_id=issue.id,
                details={"note": validation_note},
            )
        else:
            issue.status = "reopened"
            issue.blockers_json = [*issue.blockers_json, f"Reopened: {validation_note}"]
            db.add(
                FollowUp(
                    issue_id=issue.id,
                    target_role_or_user="engineer",
                    channel="in_app",
                    message=f"{issue.issue_key} reopened after validation failure: {validation_note}",
                    status="pending",
                )
            )
            record_audit_event(
                db,
                org_id=issue.org_id,
                actor_user_id=actor_user_id,
                actor_role=actor_role,
                action="issue.reopened",
                entity_type="issue",
                entity_id=issue.id,
                details={"reason": validation_note},
            )
        db.flush()
        return issue

    def sync_pending_approvals_followup(self, db: Session, issue: Issue) -> int:
        pending = (
            db.query(Approval)
            .filter(Approval.issue_id == issue.id, Approval.status == "pending")
            .count()
        )
        return pending
