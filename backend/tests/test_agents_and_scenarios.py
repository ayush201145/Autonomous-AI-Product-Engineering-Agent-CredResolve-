from __future__ import annotations

from app.agents.knowledge import KnowledgeAgent
from app.agents.orchestrator import AgentOrchestrator
from app.agents.ownership import OwnershipAgent
from app.agents.product_management import ProductManagementAgent
from app.models.entities import (
    Approval,
    AuditEvent,
    Classification,
    Conversation,
    Evidence,
    Investigation,
    Issue,
    PRD,
    PRDRevision,
    RequirementConflict,
    Ticket,
    User,
)


def _make_convo(session, user: User, title: str, tag: str | None = None) -> Conversation:
    c = Conversation(org_id=user.org_id, user_id=user.id, title=title, scenario_tag=tag)
    session.add(c)
    session.flush()
    return c


def test_scenario_1_ambiguous_bug_multi_turn_and_sandbox_fix(test_db) -> None:
    session, _ = test_db
    ops = session.query(User).filter(User.email == "ops@credresolve.local").first()
    orch = AgentOrchestrator()
    convo = _make_convo(session, ops, "Collection dashboard numbers wrong", "scenario_1")

    # Turn 1: Ambiguous statement -> asks clarifying questions & challenges ambiguity
    t1 = orch.process_turn(
        session,
        conversation=convo,
        user=ops,
        content="The collection dashboard is showing incorrect numbers.",
    )
    assert t1["workflow_stage"] == "gathering_context"
    assert t1["requirement_state"]["ready_for_routing"] is False
    assert len(t1["requirement_state"]["assumptions_challenged"]) >= 1

    # Turn 2: User supplies specifics -> classifies bug, investigates sample_app, patches & validates in sandbox
    t2 = orch.process_turn(
        session,
        conversation=convo,
        user=ops,
        content="Net collected shows 148500 instead of 123500 for 2026-12-12.",
    )
    assert t2["issue_type"] == "bug"
    assert t2["issue_status"] == "awaiting_approval"

    issue = session.query(Issue).filter(Issue.id == t2["issue_id"]).first()
    inv = session.query(Investigation).filter(Investigation.issue_id == issue.id).first()
    assert inv is not None
    assert inv.status == "awaiting_approval"
    assert inv.test_exit_code == 0
    assert "REVERSED" in (inv.proposed_patch_diff or "")
    assert inv.pr_reference is not None

    ev_types = {e.source_type for e in session.query(Evidence).filter(Evidence.issue_id == issue.id).all()}
    assert {"log", "db_query", "source_code", "test_run"}.issubset(ev_types)

    appr = session.query(Approval).filter(Approval.issue_id == issue.id, Approval.approval_type == "code_patch").first()
    assert appr is not None and appr.status == "pending"


def test_scenario_2_and_4_ambiguous_requirement_prd_and_conflict(test_db) -> None:
    session, _ = test_db
    pm = session.query(User).filter(User.email == "pm@credresolve.local").first()
    orch = AgentOrchestrator()
    convo = _make_convo(session, pm, "AI for agent productivity", "scenario_2")

    # Turn 1: Ambiguous business request
    t1 = orch.process_turn(
        session,
        conversation=convo,
        user=pm,
        content="We need AI to improve agent productivity.",
    )
    assert t1["workflow_stage"] == "gathering_context"
    assert t1["requirement_state"]["ready_for_routing"] is False

    # Turn 2: Context provided -> generates structured PRD + tickets
    t2 = orch.process_turn(
        session,
        conversation=convo,
        user=pm,
        content="Collection agents spend too much time writing wrap-up notes after calls; target is reducing wrap-up time by 35%.",
    )
    assert t2["issue_type"] == "new_feature"
    assert t2["workflow_stage"] == "prd_generated"

    prd = session.query(PRD).filter(PRD.issue_id == t2["issue_id"]).first()
    assert prd is not None
    assert len(prd.alternative_solutions_json) >= 2
    assert len(prd.acceptance_criteria_json) >= 2
    assert len(prd.success_metrics_json) >= 2
    tickets = session.query(Ticket).filter(Ticket.prd_id == prd.id).all()
    assert len(tickets) >= 2

    # Scenario 4: Second stakeholder gives contradictory requirement -> preserved, NOT silently overwritten!
    original_reqs = list(prd.requirements_json)
    t3 = orch.process_turn(
        session,
        conversation=convo,
        user=pm,
        content="Auto-send WhatsApp messages immediately after 8 PM without agent review.",
        stakeholder_name="VP Sales",
    )
    session.refresh(prd)
    assert prd.status == "conflict_detected"
    assert prd.requirements_json == original_reqs  # No silent overwrite!
    assert "VP Sales" in t3["assistant_message"]["content"]

    conflict = session.query(RequirementConflict).filter(RequirementConflict.prd_id == prd.id).first()
    assert conflict is not None
    assert conflict.status == "open"
    assert conflict.stakeholder_b == "VP Sales"

    # Explicit conflict resolution creates PRD v2 revision
    issue = session.query(Issue).filter(Issue.id == t2["issue_id"]).first()
    rev2 = ProductManagementAgent().resolve_conflict(
        session,
        conflict=conflict,
        prd=prd,
        issue=issue,
        resolution_choice="keep_a",
        merged_statement=None,
        resolution_note="Compliance policy overrides after-hours auto-messaging.",
        user_id=pm.id,
        user_role=pm.role.name,
    )
    assert rev2.version == 2
    assert prd.status == "pending_approval"


def test_scenario_3_incorrect_initial_classification_reclassifies_compliance(test_db) -> None:
    session, _ = test_db
    ops = session.query(User).filter(User.email == "ops@credresolve.local").first()
    orch = AgentOrchestrator()
    convo = _make_convo(session, ops, "Agents cannot call after 7 PM", "scenario_3")

    t1 = orch.process_turn(
        session,
        conversation=convo,
        user=ops,
        content="The system is not allowing agents to call customers after 7 PM. Please fix this.",
    )
    assert t1["issue_type"] == "config_or_ops"
    assert t1["workflow_stage"] == "compliance_review"

    cls_history = (
        session.query(Classification)
        .filter(Classification.issue_id == t1["issue_id"])
        .order_by(Classification.id)
        .all()
    )
    assert len(cls_history) == 2
    assert cls_history[0].category == "bug" and cls_history[0].is_current is False
    assert cls_history[1].category == "config_or_ops" and cls_history[1].is_current is True

    inv = session.query(Investigation).filter(Investigation.issue_id == t1["issue_id"]).first()
    assert inv.status == "compliance_restricted"
    assert "RBI-TRAI-2024-CALLING-HOURS" in (inv.root_cause or "")


def test_scenario_5_failed_autonomous_resolution_revisits_and_escalates(test_db) -> None:
    session, _ = test_db
    eng = session.query(User).filter(User.email == "eng@credresolve.local").first()
    orch = AgentOrchestrator()
    convo = _make_convo(session, eng, "WhatsApp reminders failing", "scenario_5")

    t1 = orch.process_turn(
        session,
        conversation=convo,
        user=eng,
        content="Customers are not receiving WhatsApp payment messages. Please investigate logs and fix whatsapp delivery.",
    )
    assert t1["issue_status"] == "escalated"
    assert t1["workflow_stage"] == "escalated"

    inv = session.query(Investigation).filter(Investigation.issue_id == t1["issue_id"]).first()
    assert inv.status == "escalated"
    assert inv.attempt_count == 2
    assert inv.test_exit_code != 0
    assert len(inv.hypotheses_json) == 2
    assert "escalated" in t1["assistant_message"]["content"].lower()


def test_ownership_reopening_and_knowledge_feedback(test_db) -> None:
    session, _ = test_db
    eng = session.query(User).filter(User.email == "eng@credresolve.local").first()
    ops = session.query(User).filter(User.email == "ops@credresolve.local").first()
    orch = AgentOrchestrator()

    convo = _make_convo(session, ops, "Dashboard numbers off")
    t1 = orch.process_turn(
        session,
        conversation=convo,
        user=ops,
        content="Collection dashboard net collected is wrong for 2026-12-12, please check logs now.",
    )
    issue = session.query(Issue).filter(Issue.id == t1["issue_id"]).first()

    # Validate resolution passes -> resolved + recorded to Knowledge Base
    own = OwnershipAgent()
    own.validate_resolution(
        session,
        issue=issue,
        validation_passed=True,
        validation_note="Verified ledger delta = 0 after patch",
        actor_user_id=eng.id,
        actor_role=eng.role.name,
    )
    assert issue.status == "resolved"

    # Reopen if issue persists
    t2 = orch.process_turn(
        session,
        conversation=convo,
        user=ops,
        content="The dashboard numbers are still broken for another branch, please reopen.",
    )
    session.refresh(issue)
    assert issue.status == "reopened"
    assert "reopened" in t2["assistant_message"]["content"].lower()

    # Duplicate detection finds existing similar issue
    ka = KnowledgeAgent()
    dups = ka.detect_duplicates(
        session,
        org_id=ops.org_id,
        query="Collection dashboard net collected is wrong for 2026-12-12",
    )
    assert len(dups) >= 1
    assert dups[0]["issue_key"] == issue.issue_key
