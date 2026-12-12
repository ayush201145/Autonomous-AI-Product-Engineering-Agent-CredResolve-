from __future__ import annotations

from sample_app.services.dialer import can_place_outbound_call


def test_outbound_call_allowed_during_business_hours() -> None:
    decision = can_place_outbound_call(hour_ist=11)
    assert decision.allowed is True
    assert decision.policy_id == "RBI-TRAI-2024-CALLING-HOURS"


def test_outbound_call_blocked_after_7pm_compliance_rule() -> None:
    decision = can_place_outbound_call(hour_ist=19)
    assert decision.allowed is False
    assert "RBI-TRAI-2024-CALLING-HOURS" in decision.reason


def test_outbound_call_blocked_for_dnd_customer() -> None:
    decision = can_place_outbound_call(hour_ist=14, is_dnd_registered=True)
    assert decision.allowed is False
    assert "DND" in decision.reason
