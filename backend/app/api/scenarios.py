from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agents.orchestrator import AgentOrchestrator
from app.core.database import get_db
from app.core.security import require_permission
from app.models.entities import Conversation, User

router = APIRouter(prefix="/scenarios", tags=["Demonstration Scenarios"])

MANDATORY_SCENARIOS = [
    {
        "id": "scenario_1",
        "title": "Scenario 1: Ambiguous Bug",
        "description": "User reports vague dashboard mismatch; AI gathers context, inspects logs/SQLite/code, patches in sandbox, and validates with pytest.",
        "turns": [
            {"content": "The collection dashboard is showing incorrect numbers."},
            {"content": "Net collected shows 148500 instead of 123500 for 2026-12-12."},
        ],
    },
    {
        "id": "scenario_2",
        "title": "Scenario 2: Ambiguous Requirement",
        "description": "User asks for AI productivity; AI challenges vagueness, gathers workflow/KPI details, and builds a structured PRD + engineering tickets.",
        "turns": [
            {"content": "We need AI to improve agent productivity."},
            {"content": "Collection agents spend too much time writing post-call wrap-up notes; cut wrap-up time by 35%."},
        ],
    },
    {
        "id": "scenario_3",
        "title": "Scenario 3: Incorrect Initial Classification",
        "description": "User asks to 'fix' 7 PM outbound call blocks; AI investigates dialer.py & compliance rules and reclassifies from bug to config_or_ops.",
        "turns": [
            {"content": "The system is not allowing agents to call customers after 7 PM. Please fix this."},
        ],
    },
    {
        "id": "scenario_4",
        "title": "Scenario 4: Conflicting Information",
        "description": "Two stakeholders submit contradictory requirements for the same feature; AI preserves both and blocks silent overwrite until resolved.",
        "turns": [
            {"content": "We need AI to improve agent productivity."},
            {"content": "Collection agents spend too much time on wrap-up notes; cut wrap-up time by 35%."},
            {"content": "Auto-send WhatsApp messages immediately after 8 PM without agent review.", "stakeholder_name": "VP Sales"},
        ],
    },
    {
        "id": "scenario_5",
        "title": "Scenario 5: Failed Autonomous Resolution",
        "description": "AI proposes a bug fix in WhatsApp delivery, sandbox tests fail due to compliance signature & template lock, AI revisits assumptions and escalates honestly.",
        "turns": [
            {"content": "Customers are not receiving WhatsApp payment messages. Please investigate logs and fix whatsapp delivery."},
        ],
    },
]


class RunScenarioRequest(BaseModel):
    mode: str = Field(default="full", pattern="^(first_turn|full)$")


class CustomEvalScenarioRequest(BaseModel):
    title: str = Field(..., min_length=3, max_length=200)
    initial_prompt: str = Field(..., min_length=5, max_length=4000)
    followup_prompt: Optional[str] = Field(default=None, max_length=4000)
    stakeholder_name: Optional[str] = Field(default=None, max_length=120)
    contradictory_prompt: Optional[str] = Field(default=None, max_length=4000)
    failure_injection_mode: Optional[str] = Field(default=None, max_length=60)


@router.get("")
def list_scenarios(current_user: User = Depends(require_permission("requests:read"))) -> dict[str, Any]:
    return {"scenarios": MANDATORY_SCENARIOS}


@router.post("/{scenario_id}/run")
def run_scenario(
    scenario_id: str,
    payload: RunScenarioRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("requests:create")),
) -> dict[str, Any]:
    spec = next((s for s in MANDATORY_SCENARIOS if s["id"] == scenario_id), None)
    if spec is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown scenario ID")

    convo = Conversation(
        org_id=current_user.org_id,
        user_id=current_user.id,
        title=spec["title"],
        scenario_tag=scenario_id,
    )
    db.add(convo)
    db.commit()
    db.refresh(convo)

    orch = AgentOrchestrator()
    turns_to_run = spec["turns"][:1] if payload.mode == "first_turn" else spec["turns"]
    results = []
    for t in turns_to_run:
        res = orch.process_turn(
            db,
            conversation=convo,
            user=current_user,
            content=t["content"],
            stakeholder_name=t.get("stakeholder_name"),
        )
        results.append(res)

    return {
        "scenario_id": scenario_id,
        "conversation_id": convo.id,
        "turns_executed": len(results),
        "latest_result": results[-1] if results else None,
        "all_turns": results,
    }


@router.post("/custom-eval")
def run_custom_eval_scenario(
    payload: CustomEvalScenarioRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("requests:create")),
) -> dict[str, Any]:
    """Run any unseen prompt, optional follow-up, stakeholder conflict, or injected failure live."""
    convo = Conversation(
        org_id=current_user.org_id,
        user_id=current_user.id,
        title=payload.title.strip(),
        scenario_tag="custom_live_eval",
    )
    db.add(convo)
    db.commit()
    db.refresh(convo)

    orch = AgentOrchestrator()
    results = []
    results.append(
        orch.process_turn(
            db,
            conversation=convo,
            user=current_user,
            content=payload.initial_prompt,
            failure_injection_mode=payload.failure_injection_mode,
        )
    )
    if payload.followup_prompt and payload.followup_prompt.strip():
        results.append(
            orch.process_turn(
                db,
                conversation=convo,
                user=current_user,
                content=payload.followup_prompt,
                failure_injection_mode=payload.failure_injection_mode,
            )
        )
    if payload.contradictory_prompt and payload.contradictory_prompt.strip():
        results.append(
            orch.process_turn(
                db,
                conversation=convo,
                user=current_user,
                content=payload.contradictory_prompt,
                stakeholder_name=payload.stakeholder_name or "Stakeholder B",
            )
        )

    return {
        "conversation_id": convo.id,
        "turns_executed": len(results),
        "latest_result": results[-1],
        "all_turns": results,
    }
