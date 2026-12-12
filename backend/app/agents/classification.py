from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agents.knowledge import KnowledgeAgent
from app.llm.providers import LLMRouter
from app.llm.types import LLMMessage, LLMResponse
from app.models.entities import Classification, Issue
from app.services.audit import record_audit_event

VALID_CATEGORIES = ("bug", "new_feature", "enhancement", "config_or_ops", "duplicate")


class ClassificationOutput(BaseModel):
    category: str
    confidence: float
    rationale: str
    evidence: list[str] = Field(default_factory=list)


class ClassificationAgent:
    """Classifies requests across 5 categories and records classification/reclassification history."""

    def __init__(self, knowledge_agent: KnowledgeAgent | None = None) -> None:
        self.knowledge_agent = knowledge_agent or KnowledgeAgent()

    def classify_issue(
        self,
        db: Session,
        *,
        router: LLMRouter,
        issue: Issue,
        slots: dict[str, Any],
        investigation_evidence: list[str] | None = None,
        actor_user_id: int | None = None,
        actor_role: str = "system",
    ) -> tuple[Classification, bool, LLMResponse]:
        """Classify or reclassify an issue. Returns (classification_row, was_reclassified, llm_resp)."""
        duplicates = self.knowledge_agent.detect_duplicates(
            db,
            org_id=issue.org_id,
            query=f"{issue.title} {issue.description}",
            exclude_issue_id=issue.id,
        )
        kb_hits = self.knowledge_agent.search_knowledge(
            db,
            org_id=issue.org_id,
            query=f"{issue.title} {issue.description}",
            limit=3,
        )

        if router.provider != "local_adapter" and router.get_provider_status()["live_llm_ready"] and not duplicates:
            system_prompt = (
                "You are an engineering triage Classification Agent. Classify the request into exactly one of: "
                "bug, new_feature, enhancement, config_or_ops, duplicate. "
                "If evidence shows an intentional compliance rule or policy setting (like calling hours), classify as config_or_ops. "
                "Return JSON with: category, confidence (0..1), rationale, evidence (list of strings)."
            )
            user_prompt = (
                f"Issue: {issue.title}\nDescription: {issue.description}\nSlots: {slots}\n"
                f"Investigation evidence: {investigation_evidence or []}\n"
                f"Knowledge matches: {[{'title': k['title'], 'status': k['status']} for k in kb_hits]}"
            )
            parsed, llm_resp = router.complete_structured(
                ClassificationOutput,
                [LLMMessage(role="system", content=system_prompt), LLMMessage(role="user", content=user_prompt)],
                fallback_factory=lambda: self._deterministic_classify(
                    issue, slots, duplicates, kb_hits, investigation_evidence or []
                ),
            )
        else:
            llm_resp = router.chat([LLMMessage(role="user", content=issue.description)])
            parsed = self._deterministic_classify(
                issue, slots, duplicates, kb_hits, investigation_evidence or []
            )

        category = parsed.category if parsed.category in VALID_CATEGORIES else "bug"
        current = (
            db.query(Classification)
            .filter(Classification.issue_id == issue.id, Classification.is_current.is_(True))
            .first()
        )
        was_reclassified = current is not None and current.category != category

        if current is not None and current.category == category and abs(current.confidence - parsed.confidence) < 0.05:
            return current, False, llm_resp

        if current is not None:
            current.is_current = False

        row = Classification(
            issue_id=issue.id,
            category=category,
            confidence=round(min(0.99, max(0.1, parsed.confidence)), 2),
            rationale=parsed.rationale,
            evidence_json=parsed.evidence,
            model_used=f"{llm_resp.provider}:{llm_resp.model}",
            is_current=True,
        )
        db.add(row)
        issue.current_type = category
        db.flush()

        if was_reclassified:
            record_audit_event(
                db,
                org_id=issue.org_id,
                actor_user_id=actor_user_id,
                actor_role=actor_role,
                action="classification.reclassified",
                entity_type="issue",
                entity_id=issue.id,
                details={
                    "previous_category": current.category if current else None,
                    "new_category": category,
                    "rationale": parsed.rationale,
                },
            )
        return row, was_reclassified, llm_resp

    def _deterministic_classify(
        self,
        issue: Issue,
        slots: dict[str, Any],
        duplicates: list[dict[str, Any]],
        kb_hits: list[dict[str, Any]],
        investigation_evidence: list[str],
    ) -> ClassificationOutput:
        combined = f"{issue.title} {issue.description} {' '.join(investigation_evidence)}".lower()

        if duplicates and duplicates[0]["similarity"] >= 0.82:
            top = duplicates[0]
            return ClassificationOutput(
                category="duplicate",
                confidence=min(0.95, duplicates[0]["similarity"]),
                rationale=f"High similarity ({top['similarity']}) to existing issue {top['issue_key']}: '{top['title']}'.",
                evidence=[f"Matched {top['issue_key']} (status={top['status']})"],
            )

        # Evidence-driven reclassification to config_or_ops when compliance rule or config block is confirmed
        if any(
            marker in combined
            for marker in [
                "intentional compliance restriction",
                "blocked_compliance",
                "dialer blocks outbound calls",
                "dialer.py and sample_app/config/compliance_rules.json",
                "feature flag",
            ]
        ):
            return ClassificationOutput(
                category="config_or_ops",
                confidence=0.94,
                rationale=(
                    "Investigation evidence confirms this behavior is governed by an intentional compliance/configuration "
                    "rule (RBI-TRAI-2024-CALLING-HOURS, 09:00-19:00 IST) rather than a software defect."
                ),
                evidence=investigation_evidence[:4] or ["Matched compliance_rules.json and dialer.py policy check"],
            )

        if any(w in combined for w in ["improve ", "productivity", "new ", "we need ", "add option", "build ", "capability"]):
            if any(w in combined for w in ["existing", "improve", "faster", "slow", "enhance", "export csv"]) and "ai " not in combined:
                return ClassificationOutput(
                    category="enhancement",
                    confidence=0.82,
                    rationale="Request asks to extend or improve an existing product capability.",
                    evidence=[f"Domain={slots.get('domain_area', 'general')}"],
                )
            return ClassificationOutput(
                category="new_feature",
                confidence=0.88,
                rationale="Request proposes a new capability/product workflow not currently supported in CredCollect Ops.",
                evidence=[k["title"] for k in kb_hits[:2]] or ["No existing capability found in product docs"],
            )

        return ClassificationOutput(
            category="bug",
            confidence=0.84,
            rationale="Symptom describes unexpected runtime behavior or data discrepancy in an existing service.",
            evidence=investigation_evidence[:3] or [f"Domain={slots.get('domain_area', 'general')}"],
        )
