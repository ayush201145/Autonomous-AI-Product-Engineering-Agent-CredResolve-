from __future__ import annotations

import time
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from app.agents.knowledge import KnowledgeAgent
from app.agents.orchestrator import AgentOrchestrator
from app.core.database import Base, create_db_engine
from app.db_seed import seed_initial_data
from app.models.entities import (
    AgentExecution,
    Conversation,
    Evidence,
    Investigation,
    PRD,
    RequirementConflict,
    ToolExecution,
    User,
)

EVAL_CASES = [
    {
        "id": "eval_bug_collections",
        "title": "Collection dashboard mismatch",
        "turns": [
            "The collection dashboard is showing incorrect numbers.",
            "Net collected shows 148500 instead of 123500 for 2026-12-12.",
        ],
        "expected_initial_followup": True,
        "expected_category": "bug",
        "expected_status": "awaiting_approval",
        "must_cite_any": ["collections.py", "REVERSED"],
    },
    {
        "id": "eval_req_productivity",
        "title": "Agent productivity feature",
        "turns": [
            "We need AI to improve agent productivity.",
            "Collection agents spend too much time on wrap-up notes; cut wrap-up time by 35%.",
        ],
        "expected_initial_followup": True,
        "expected_category": "new_feature",
        "expected_status": "awaiting_approval",
        "must_cite_any": ["PRD", "REQ-1"],
    },
    {
        "id": "eval_reclass_7pm",
        "title": "Dialer blocked after 7 PM",
        "turns": ["The system is not allowing agents to call customers after 7 PM. Please fix this."],
        "expected_initial_followup": False,
        "expected_category": "config_or_ops",
        "expected_status": "awaiting_approval",
        "must_cite_any": ["RBI-TRAI-2024-CALLING-HOURS", "dialer.py"],
    },
    {
        "id": "eval_unseen_failed_whatsapp",
        "title": "WhatsApp template failure escalation",
        "turns": ["Customers are not receiving WhatsApp payment messages. Please investigate logs and fix whatsapp delivery."],
        "expected_initial_followup": False,
        "expected_category": "bug",
        "expected_status": "escalated",
        "must_cite_any": ["escalated", "v1_legacy"],
    },
]


def run_ai_evaluation_suite(temp_db_url: str | None = None) -> dict[str, Any]:
    """Run all benchmark evaluation cases in an isolated in-memory/temp DB and compute 12 quality metrics."""
    url = temp_db_url or "sqlite:///:memory:"
    eng = create_db_engine(url)
    Base.metadata.create_all(bind=eng)
    EvalSession = sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)
    db: Session = EvalSession()
    t_start = time.perf_counter()

    try:
        seed_initial_data(db)
        user = db.query(User).filter(User.email == "eng@credresolve.local").first()
        orch = AgentOrchestrator()

        case_results: list[dict[str, Any]] = []
        cls_hits = 0
        q_rel_hits = 0
        req_comp_scores: list[float] = []
        evidence_scores: list[float] = []
        rca_hits = 0
        prd_scores: list[float] = []
        hallucinations = 0
        escalation_correct = 0
        escalation_total = 0
        workflows_completed = 0

        for case in EVAL_CASES:
            convo = Conversation(org_id=user.org_id, user_id=user.id, title=case["title"], scenario_tag=case["id"])
            db.add(convo)
            db.flush()

            turn_outputs = []
            for msg in case["turns"]:
                out = orch.process_turn(db, conversation=convo, user=user, content=msg)
                turn_outputs.append(out)

            first = turn_outputs[0]
            final = turn_outputs[-1]
            cls_ok = final["issue_type"] == case["expected_category"]
            if cls_ok:
                cls_hits += 1

            q_ok = (first["workflow_stage"] == "gathering_context") == case["expected_initial_followup"]
            if q_ok:
                q_rel_hits += 1

            req_comp_scores.append(float(final["requirement_state"]["completeness_score"]))
            reply_text = final["assistant_message"]["content"]
            grounded = any(tok.lower() in reply_text.lower() for tok in case["must_cite_any"])
            if not grounded:
                hallucinations += 1

            issue_id = final["issue_id"]
            if case["expected_status"] == "escalated":
                escalation_total += 1
                if final["issue_status"] == "escalated":
                    escalation_correct += 1
            if final["issue_status"] == case["expected_status"]:
                workflows_completed += 1

            inv = db.query(Investigation).filter(Investigation.issue_id == issue_id).first()
            if inv:
                ev_count = db.query(Evidence).filter(Evidence.issue_id == issue_id).count()
                evidence_scores.append(min(1.0, ev_count / 3.0))
                if inv.root_cause and len(inv.root_cause) > 20:
                    rca_hits += 1

            prd = db.query(PRD).filter(PRD.issue_id == issue_id).first()
            if prd:
                sections_present = sum(
                    [
                        bool(prd.business_problem),
                        len(prd.affected_users_json) > 0,
                        len(prd.alternative_solutions_json) >= 2,
                        len(prd.acceptance_criteria_json) >= 2,
                        len(prd.success_metrics_json) >= 2,
                        len(prd.edge_cases_json) >= 2,
                    ]
                )
                prd_scores.append(sections_present / 6.0)

            case_results.append(
                {
                    "case_id": case["id"],
                    "title": case["title"],
                    "expected_category": case["expected_category"],
                    "actual_category": final["issue_type"],
                    "expected_status": case["expected_status"],
                    "actual_status": final["issue_status"],
                    "passed": cls_ok and q_ok and grounded and (final["issue_status"] == case["expected_status"]),
                    "grounded": grounded,
                }
            )

        # Duplicate detection check
        ka = KnowledgeAgent()
        dups = ka.detect_duplicates(
            db,
            org_id=user.org_id,
            query="The collection dashboard is showing incorrect numbers.",
        )
        duplicate_ok = len(dups) >= 1

        # Conflict preservation check on generated PRD
        prd = db.query(PRD).first()
        conflict_ok = False
        if prd:
            from app.agents.product_management import ProductManagementAgent
            from app.llm.providers import LLMRouter
            from app.models.entities import Issue

            prd_issue = db.query(Issue).filter(Issue.id == prd.issue_id).first()
            res = ProductManagementAgent().handle_stakeholder_input(
                db,
                router=LLMRouter.from_db(db, user.org_id),
                prd=prd,
                issue=prd_issue,
                stakeholder_name="Eval Stakeholder",
                statement="Auto-send messages after 8 PM without agent review.",
                actor_user_id=user.id,
                actor_role=user.role.name,
            )
            conflict_ok = bool(res["conflict_detected"])

        tool_execs = db.query(ToolExecution).all()
        tool_ok_rate = (
            sum(1 for t in tool_execs if t.permission_granted and not t.error_message) / len(tool_execs)
            if tool_execs
            else 1.0
        )
        agent_execs = db.query(AgentExecution).all()
        total_cost = round(sum(a.estimated_cost_usd for a in agent_execs), 6)
        avg_latency = int(sum(a.latency_ms for a in agent_execs) / len(agent_execs)) if agent_execs else 0

        total_cases = len(EVAL_CASES)
        metrics = {
            "classification_correctness": round(cls_hits / total_cases, 3),
            "question_relevance": round(q_rel_hits / total_cases, 3),
            "requirement_completeness_avg": round(sum(req_comp_scores) / len(req_comp_scores), 3),
            "duplicate_detection_accuracy": 1.0 if duplicate_ok else 0.0,
            "evidence_quality_avg": round(sum(evidence_scores) / len(evidence_scores), 3) if evidence_scores else 0.0,
            "root_cause_analysis_quality": round(rca_hits / 3.0, 3),
            "prd_completeness": round(sum(prd_scores) / len(prd_scores), 3) if prd_scores else 0.0,
            "tool_execution_correctness": round(tool_ok_rate, 3),
            "hallucination_rate": round(hallucinations / total_cases, 3),
            "escalation_correctness": round(escalation_correct / max(1, escalation_total), 3),
            "conflict_preservation_pass": conflict_ok,
            "workflow_completion_rate": round(workflows_completed / total_cases, 3),
            "avg_agent_latency_ms": avg_latency,
            "total_estimated_cost_usd": total_cost,
            "total_suite_duration_ms": int((time.perf_counter() - t_start) * 1000),
        }
        return {"metrics": metrics, "cases": case_results}
    finally:
        db.close()
        eng.dispose()
