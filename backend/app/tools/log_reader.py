from __future__ import annotations

from pathlib import Path
from typing import Any

from app.core.config import settings
from app.core.security import detect_prompt_injection, wrap_untrusted_data


def query_logs(
    filename: str | None = None,
    level: str | None = None,
    keyword: str | None = None,
    limit: int = 40,
) -> dict[str, Any]:
    logs_dir = (settings.resolved_sandbox_source / "logs").resolve()
    if not logs_dir.is_dir():
        return {"entries": [], "summary": "No logs directory found"}

    if filename:
        candidate = (logs_dir / Path(filename).name).resolve()
        if logs_dir not in candidate.parents or not candidate.is_file():
            raise FileNotFoundError(f"Log file '{filename}' not found")
        log_files = [candidate]
    else:
        log_files = sorted(logs_dir.glob("*.log"))

    entries: list[dict[str, str]] = []
    warnings: list[str] = []
    lvl = level.upper().strip() if level else None
    kw = keyword.lower().strip() if keyword else None

    for lf in log_files:
        for line in lf.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            if lvl and f" {lvl} " not in line.upper():
                continue
            if kw and kw not in line.lower():
                continue
            inj = detect_prompt_injection(line)
            if inj:
                warnings.extend(inj)
            entries.append({"file": lf.name, "line": line})
            if len(entries) >= limit:
                break
        if len(entries) >= limit:
            break

    raw_text = "\n".join(f"[{e['file']}] {e['line']}" for e in entries)
    return {
        "entries": entries,
        "wrapped_content": wrap_untrusted_data("logs", raw_text),
        "prompt_injection_warnings": warnings,
        "summary": f"Retrieved {len(entries)} log lines",
    }
