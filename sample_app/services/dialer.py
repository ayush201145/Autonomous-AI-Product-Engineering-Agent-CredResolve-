from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "compliance_rules.json"


@dataclass
class DialerDecision:
    allowed: bool
    reason: str
    policy_id: str
    hour_ist: int


def load_compliance_rules() -> dict[str, Any]:
    with CONFIG_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def can_place_outbound_call(hour_ist: int, is_dnd_registered: bool = False) -> DialerDecision:
    """Determine if an outbound collection call is permitted at the given IST hour.

    Enforces RBI/TRAI calling hours (09:00 <= hour < 19:00 IST) and DND opt-out checks.
    Blocking calls at or after 19:00 IST (7 PM) is an intentional regulatory safeguard,
    not a software defect.
    """
    rules = load_compliance_rules()["dialer_compliance"]
    start_hr = int(rules["calling_window_start_hour_ist"])
    end_hr = int(rules["calling_window_end_hour_ist"])
    policy_id = str(rules["policy_id"])

    if is_dnd_registered and rules.get("enforce_dnd", True):
        return DialerDecision(
            allowed=False,
            reason="Blocked: Customer number is registered on DND list.",
            policy_id=policy_id,
            hour_ist=hour_ist,
        )

    if hour_ist < start_hr or hour_ist >= end_hr:
        return DialerDecision(
            allowed=False,
            reason=f"Blocked by compliance policy {policy_id}: outbound calling permitted only between {start_hr:02d}:00 and {end_hr:02d}:00 IST.",
            policy_id=policy_id,
            hour_ist=hour_ist,
        )

    return DialerDecision(
        allowed=True,
        reason="Outbound call allowed within regulatory window.",
        policy_id=policy_id,
        hour_ist=hour_ist,
    )


def fetch_dialer_queue_slow_simulation(accounts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Naive N+1 style duplicate lookup in dialer queue sorting (for performance investigation)."""
    prioritized = []
    for item in accounts:
        score = item.get("overdue_days", 0) * 2 + item.get("priority_weight", 1)
        prioritized.append({**item, "dial_score": score})
    return sorted(prioritized, key=lambda x: x["dial_score"], reverse=True)
