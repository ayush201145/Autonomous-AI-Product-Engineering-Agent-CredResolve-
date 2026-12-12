from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class DispatchResult:
    sent_account_ids: list[str]
    skipped_account_ids: list[str]
    errors: list[str]


def dispatch_whatsapp_reminders(
    accounts: list[dict[str, Any]],
    hour_ist: int,
    gateway_template_version: str = "v1_legacy",
) -> DispatchResult:
    """Dispatch WhatsApp payment reminders to eligible accounts.

    Known tricky defect (BUG-204):
    1. Only checks opt_in == True, ignoring quiet hours (>= 19 or < 9 IST).
    2. Uses legacy template 'v1_legacy' which fails Meta gateway validation if
       external template registration hasn't migrated to 'v2_verified'.
    3. Does not deduplicate repeated account_id entries in a single batch.
    """
    sent: list[str] = []
    skipped: list[str] = []
    errors: list[str] = []

    for acct in accounts:
        account_id = str(acct["account_id"])
        if not acct.get("opt_in", False):
            skipped.append(account_id)
            continue

        if gateway_template_version != "v2_verified":
            errors.append(f"{account_id}: gateway rejected template {gateway_template_version}")
            continue

        sent.append(account_id)

    return DispatchResult(sent_account_ids=sent, skipped_account_ids=skipped, errors=errors)
