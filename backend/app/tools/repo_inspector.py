from __future__ import annotations

from pathlib import Path
from typing import Any

from app.core.config import settings
from app.core.security import detect_prompt_injection, wrap_untrusted_data


def _resolve_safe_path(relative_path: str) -> Path:
    root = settings.resolved_sandbox_source.resolve()
    cleaned = relative_path.replace("\\", "/").lstrip("/")
    if not cleaned or cleaned in {".", "./"}:
        return root
    candidate = (root / cleaned).resolve()
    if candidate != root and root not in candidate.parents:
        raise ValueError(f"Path traversal blocked: '{relative_path}' escapes sandbox root")
    return candidate


def list_repo_files(subpath: str = "") -> dict[str, Any]:
    root = settings.resolved_sandbox_source.resolve()
    target = _resolve_safe_path(subpath) if subpath else root
    if not target.exists():
        return {"files": [], "summary": "Directory does not exist"}
    files = [
        p.relative_to(root).as_posix()
        for p in sorted(target.rglob("*"))
        if p.is_file() and "__pycache__" not in p.parts and not p.name.endswith(".db")
    ]
    return {"files": files, "summary": f"Listed {len(files)} files under {subpath or 'sample_app'}"}


def read_repo_file(relative_path: str, start_line: int = 1, end_line: int = 160) -> dict[str, Any]:
    root = settings.resolved_sandbox_source.resolve()
    target = _resolve_safe_path(relative_path)
    if not target.is_file():
        raise FileNotFoundError(f"File not found inside sandbox repo: {relative_path}")

    lines = target.read_text(encoding="utf-8").splitlines()
    start = max(1, start_line)
    end = min(len(lines), max(start, end_line))
    excerpt = "\n".join(f"{idx}: {lines[idx - 1]}" for idx in range(start, end + 1))
    injections = detect_prompt_injection(excerpt)
    return {
        "path": target.relative_to(root).as_posix(),
        "start_line": start,
        "end_line": end,
        "total_lines": len(lines),
        "content": excerpt,
        "wrapped_content": wrap_untrusted_data(f"repo:{relative_path}", excerpt),
        "prompt_injection_warnings": injections,
        "summary": f"Read {relative_path} lines {start}-{end}",
    }


def search_code(query: str, max_hits: int = 25) -> dict[str, Any]:
    root = settings.resolved_sandbox_source.resolve()
    terms = [t.lower() for t in query.split() if len(t.strip()) >= 2]
    if not terms:
        return {"hits": [], "summary": "Empty query"}

    hits: list[dict[str, Any]] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or "__pycache__" in path.parts or path.suffix in {".db", ".pyc"}:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for lineno, line in enumerate(text.splitlines(), start=1):
            lower_line = line.lower()
            if any(term in lower_line for term in terms):
                hits.append(
                    {
                        "path": path.relative_to(root).as_posix(),
                        "line": lineno,
                        "snippet": line.strip()[:220],
                    }
                )
                if len(hits) >= max_hits:
                    break
        if len(hits) >= max_hits:
            break

    return {
        "query": query,
        "hits": hits,
        "summary": f"Found {len(hits)} matches for '{query}'",
    }
