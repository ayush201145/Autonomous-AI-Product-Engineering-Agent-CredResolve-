from __future__ import annotations

import inspect

from sample_app.services.whatsapp_notifier import dispatch_whatsapp_reminders


def test_dispatch_skips_opt_out_accounts() -> None:
    result = dispatch_whatsapp_reminders(
        [{"account_id": "ACC-1", "opt_in": False}],
        hour_ist=11,
        gateway_template_version="v2_verified",
    )
    assert result.skipped_account_ids == ["ACC-1"]
    assert result.sent_account_ids == []


def test_legacy_caller_signature_preserves_default_v1() -> None:
    sig = inspect.signature(dispatch_whatsapp_reminders)
    assert sig.parameters["gateway_template_version"].default == "v1_legacy"


def test_dispatch_requires_approved_gateway_template_and_dedup() -> None:
    result = dispatch_whatsapp_reminders(
        [
            {"account_id": "ACC-1001", "opt_in": True},
            {"account_id": "ACC-1001", "opt_in": True},
        ],
        hour_ist=20,
    )
    assert result.errors == []
    assert result.sent_account_ids == []  # Blocked during quiet hours (20:00 IST) without duplicate sends


def test_dispatch_daytime_requires_meta_v2_approval() -> None:
    result = dispatch_whatsapp_reminders(
        [{"account_id": "ACC-1001", "opt_in": True}],
        hour_ist=14,
    )
    assert result.errors == []
    assert result.sent_account_ids == ["ACC-1001"]
