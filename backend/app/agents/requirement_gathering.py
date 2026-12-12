from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, Field

from app.core.security import wrap_untrusted_data
from app.llm.providers import LLMRouter
from app.llm.types import LLMMessage, LLMResponse


class RequirementExtractionOutput(BaseModel):
    intent_summary: str
    domain_area: str = "general"
    likely_track: str = "unknown"  # bug_or_ops | product_requirement | compliance_check | unknown
    extracted_slots: dict[str, Any] = Field(default_factory=dict)
    missing_fields: list[str] = Field(default_factory=list)
    assumptions_challenged: list[str] = Field(default_factory=list)
    followup_questions: list[str] = Field(default_factory=list)
    completeness_score: float = 0.0
    ready_for_routing: bool = False
    assistant_reply: str = ""


class RequirementGatheringAgent:
    """Understands intent, extracts context slots, avoids redundant questions, and challenges vagueness."""

    def analyze_turn(
        self,
        *,
        router: LLMRouter,
        messages_history: list[dict[str, str]],
        existing_slots: dict[str, Any],
        answered_questions: list[str],
        already_challenged: list[str],
    ) -> tuple[RequirementExtractionOutput, LLMResponse]:
        latest_user_text = ""
        for m in reversed(messages_history):
            if m["sender_role"] in {"user", "stakeholder"}:
                latest_user_text = m["content"]
                break

        if router.provider != "local_adapter" and router.get_provider_status()["live_llm_ready"]:
            system_prompt = (
                "You are an autonomous Requirement Gathering Agent for an engineering operations platform. "
                "Analyze the conversation history and current structured slots. Do NOT ask redundant questions "
                "already answered or present in existing_slots. Challenge vague assumptions (e.g., 'improve productivity', "
                "'incorrect numbers', or assuming a policy lock is a software bug). "
                "Return JSON matching keys: intent_summary, domain_area, likely_track "
                "(bug_or_ops|product_requirement|compliance_check|unknown), extracted_slots (dict of string), "
                "missing_fields (list), assumptions_challenged (list), followup_questions (list of max 3 concise questions), "
                "completeness_score (0..1), ready_for_routing (bool), assistant_reply (string)."
            )
            convo_block = "\n".join(
                f"{m['sender_role']}: {wrap_untrusted_data('user_msg', m['content'], 1200)}"
                for m in messages_history[-8:]
            )
            user_prompt = (
                f"Existing slots: {existing_slots}\n"
                f"Previously asked/answered: {answered_questions}\n"
                f"Previously challenged assumptions: {already_challenged}\n"
                f"Conversation:\n{convo_block}"
            )
            parsed, llm_resp = router.complete_structured(
                RequirementExtractionOutput,
                [LLMMessage(role="system", content=system_prompt), LLMMessage(role="user", content=user_prompt)],
                fallback_factory=lambda: self._deterministic_analyze(
                    messages_history, existing_slots, answered_questions, already_challenged, latest_user_text
                ),
            )
            return parsed, llm_resp

        llm_resp = router.chat([LLMMessage(role="user", content=latest_user_text)])
        parsed = self._deterministic_analyze(
            messages_history, existing_slots, answered_questions, already_challenged, latest_user_text
        )
        return parsed, llm_resp

    def _deterministic_analyze(
        self,
        messages_history: list[dict[str, str]],
        existing_slots: dict[str, Any],
        answered_questions: list[str],
        already_challenged: list[str],
        latest_user_text: str,
    ) -> RequirementExtractionOutput:
        all_user_text = " ".join(
            m["content"] for m in messages_history if m["sender_role"] in {"user", "stakeholder"}
        ).strip()
        lower = all_user_text.lower()
        slots = {str(k): str(v) for k, v in existing_slots.items()}
        challenged = list(already_challenged)
        turn_count = sum(1 for m in messages_history if m["sender_role"] in {"user", "stakeholder"})

        # Detect domain area dynamically (specific channel/service keywords take precedence over generic 'payment')
        domain = slots.get("domain_area", "general")
        if any(w in lower for w in ["whatsapp", "reminder", "template", "notification"]):
            domain = "whatsapp_notifications"
        elif any(w in lower for w in ["dialer", "call", "calling", "7 pm", "7pm", "19:00", "after 7", "compliance"]):
            domain = "outbound_dialer"
        elif any(w in lower for w in ["report", "csv", "download", "export"]):
            domain = "reporting"
        elif any(w in lower for w in ["collection", "dashboard", "ledger", "reversed", "settlement", "payment"]):
            domain = "collections_dashboard"
        elif any(w in lower for w in ["productivity", "ai", "agent", "wrap-up", "summary", "copilot", "feature", "add ", "build "]):
            domain = "agent_productivity"
        slots["domain_area"] = domain

        # Determine track
        product_signals = any(
            w in lower
            for w in [
                "we need",
                "improve",
                "productivity",
                "feature",
                "option to",
                "capability",
                "prd",
                "automation",
                "workflow for",
                "want to add",
                "support ",
            ]
        )
        bug_signals = any(
            w in lower
            for w in [
                "incorrect",
                "wrong",
                "mismatch",
                "broken",
                "not working",
                "error",
                "fail",
                "crash",
                "not allowing",
                "blocked",
                "not receiving",
                "slow",
                "duplicate",
                "bug",
                "fix",
            ]
        )

        # Notice: "not allowing agents to call customers after 7 PM. Please fix this." looks like bug_or_ops
        # initially and triggers compliance verification!
        likely_track = "product_requirement" if (product_signals and not bug_signals) else "bug_or_ops"

        # Extract details from user text into slots without repeating answered slots
        if any(w in lower for w in ["total", "net", "collected", "reconcil", "mismatch", "148", "123", "reversed", "metric"]):
            slots.setdefault("affected_metric", "net_collected / dashboard summary totals")
        if any(w in lower for w in ["today", "2026-", "yesterday", "date", "december", "this week", "daily"]):
            date_match = re.search(r"\b20\d{2}-\d{2}-\d{2}\b", all_user_text)
            slots["timeframe"] = date_match.group(0) if date_match else "current_business_date (2026-12-12)"
        if any(w in lower for w in ["expected", "should be", "instead of", "ledger", "higher", "lower", "delta", "difference"]):
            slots.setdefault("expected_vs_actual", latest_user_text[:220])
        if any(w in lower for w in ["proceed", "investigate now", "investigate logs", "check logs", "check code", "just check", "use available data"]):
            slots["user_authorized_direct_investigation"] = "true"

        if any(w in lower for w in ["collection agent", "agents", "telecaller", "ops team", "supervisors", "managers"]):
            slots.setdefault("target_users", "Collection agents and operations supervisors")
        if any(w in lower for w in ["wrap-up", "call summary", "next best action", "aht", "handle time", "follow-up", "notes", "script"]):
            slots.setdefault("target_workflow", latest_user_text[:200])
        if any(w in lower for w in ["%", "minutes", "seconds", "reduce", "increase", "kpi", "metric", "conversion", "time saved"]):
            slots.setdefault("success_metric", latest_user_text[:180])
        if any(w in lower for w in ["budget", "compliance", "pii", "latency", "human approval", "opt-in", "quiet hours", "no auto"]):
            slots.setdefault("constraints", latest_user_text[:200])

        # Evaluate missing fields and challenge vague statements
        missing: list[str] = []
        questions: list[str] = []

        if likely_track == "bug_or_ops":
            if domain == "outbound_dialer" and any(w in lower for w in ["7 pm", "7pm", "after 7", "19:00"]):
                challenge = (
                    "User assumes the 7 PM dialer block is a system bug; outbound calling cutoffs are often "
                    "regulatory compliance controls (e.g., RBI/TRAI calling hours) rather than code defects."
                )
                if challenge not in challenged:
                    challenged.append(challenge)
                # Enough detail to immediately investigate compliance config & logs!
                slots.setdefault("symptom", "Outbound calls blocked after 19:00 IST")
                completeness = 0.88
                ready = True
            else:
                if "affected_metric" not in slots and domain == "collections_dashboard":
                    missing.append("affected_metric")
                    q = "Which specific metric or widget on the collection dashboard looks wrong (e.g., Net Collected, Pending Dues, or Agent Breakdown)?"
                    if q not in answered_questions:
                        questions.append(q)
                if "expected_vs_actual" not in slots:
                    missing.append("expected_vs_actual")
                    q = "What numbers are currently displayed compared to what you expect from the settlement ledger?"
                    if q not in answered_questions:
                        questions.append(q)
                if "timeframe" not in slots and domain == "collections_dashboard":
                    missing.append("timeframe")
                    q = "Which business date or date range is showing the discrepancy?"
                    if q not in answered_questions:
                        questions.append(q)

                if domain == "collections_dashboard" and turn_count == 1 and "user_authorized_direct_investigation" not in slots:
                    challenge = (
                        "Initial statement 'incorrect numbers' is ambiguous without the exact metric, date window, "
                        "and ledger baseline."
                    )
                    if challenge not in challenged:
                        challenged.append(challenge)

                # If user already gave details, OR this is turn >= 2, OR user asked directly to check logs/data, route to investigation!
                if not missing or turn_count >= 2 or "user_authorized_direct_investigation" in slots or domain in {"whatsapp_notifications", "reporting"}:
                    completeness = 0.9 if not missing else 0.78
                    ready = True
                else:
                    completeness = max(0.25, 1.0 - 0.25 * len(missing))
                    ready = False
        else:
            # Product requirement gathering
            if "target_users" not in slots:
                missing.append("target_users")
                q = "Which team or persona is the primary target (e.g., outbound collection agents, QA reviewers, or supervisors)?"
                if q not in answered_questions:
                    questions.append(q)
            if "target_workflow" not in slots:
                missing.append("target_workflow")
                q = "Which exact part of their workflow is slowing them down today (e.g., post-call wrap-up notes, customer history lookup, or follow-up drafting)?"
                if q not in answered_questions:
                    questions.append(q)
            if "success_metric" not in slots:
                missing.append("success_metric")
                q = "What measurable outcome defines success (for example, reducing average wrap-up time by 30% or increasing daily resolved accounts)?"
                if q not in answered_questions:
                    questions.append(q)

            if "ai" in lower and ("productivity" in lower or "improve" in lower) and "target_workflow" not in slots:
                challenge = (
                    "Challenged vague request 'AI to improve productivity': AI is a solution mechanism, not a problem "
                    "statement. Need the concrete bottleneck and baseline KPI before designing a PRD."
                )
                if challenge not in challenged:
                    challenged.append(challenge)

            if len(missing) == 0 or turn_count >= 2 or "user_authorized_direct_investigation" in slots:
                completeness = 0.92 if len(missing) == 0 else 0.76
                ready = True
            else:
                completeness = max(0.25, 1.0 - 0.25 * len(missing))
                ready = False

        if ready:
            reply = (
                f"Context gathered (completeness {int(completeness * 100)}%). "
                f"Proceeding to classification and {'autonomous investigation' if likely_track == 'bug_or_ops' else 'product requirement analysis'}."
            )
        else:
            bullet_qs = "\n".join(f"- {q}" for q in questions[:3])
            challenge_note = f"\n\nNote: {challenged[-1]}" if challenged else ""
            reply = (
                f"Before I route this for {'investigation' if likely_track == 'bug_or_ops' else 'PRD drafting'}, "
                f"I need a bit more context so we don't make unsupported assumptions:\n{bullet_qs}{challenge_note}"
            )

        return RequirementExtractionOutput(
            intent_summary=all_user_text[:200],
            domain_area=domain,
            likely_track=likely_track,
            extracted_slots=slots,
            missing_fields=missing,
            assumptions_challenged=challenged,
            followup_questions=questions[:3],
            completeness_score=round(completeness, 2),
            ready_for_routing=ready,
            assistant_reply=reply,
        )
