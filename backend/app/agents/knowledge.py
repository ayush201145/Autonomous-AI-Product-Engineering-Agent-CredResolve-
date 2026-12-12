from __future__ import annotations

import math
import re
from typing import Any

from sqlalchemy.orm import Session

from app.db_seed import compute_lightweight_embedding
from app.models.entities import Feedback, Issue, KnowledgeDocument


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def _token_overlap_score(query: str, target: str, tags: list[str] | None = None) -> float:
    q_tokens = {t for t in re.findall(r"[a-z0-9_]+", query.lower()) if len(t) >= 3}
    if not q_tokens:
        return 0.0
    t_tokens = {t for t in re.findall(r"[a-z0-9_]+", target.lower()) if len(t) >= 3}
    if tags:
        t_tokens.update(tag.lower() for tag in tags)
    if not t_tokens:
        return 0.0
    overlap = len(q_tokens & t_tokens)
    return overlap / max(1.0, math.sqrt(len(q_tokens) * min(len(t_tokens), 20)))


class KnowledgeAgent:
    """Retrieves historical issues, PRDs, rules, and feedback with metadata filtering."""

    def search_knowledge(
        self,
        db: Session,
        *,
        org_id: int,
        query: str,
        doc_type: str | None = None,
        status_filter: str | None = None,
        include_outdated: bool = True,
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        q = db.query(KnowledgeDocument).filter(KnowledgeDocument.org_id == org_id)
        if doc_type:
            q = q.filter(KnowledgeDocument.doc_type == doc_type)
        if status_filter:
            q = q.filter(KnowledgeDocument.status == status_filter)
        elif not include_outdated:
            q = q.filter(KnowledgeDocument.status != "outdated")

        docs = q.all()
        query_vec = compute_lightweight_embedding(query)
        scored: list[tuple[float, KnowledgeDocument]] = []

        for doc in docs:
            vec_score = cosine_similarity(query_vec, doc.embedding_json or [])
            lex_score = _token_overlap_score(query, f"{doc.title} {doc.content}", doc.tags_json)
            raw_score = 0.55 * vec_score + 0.45 * lex_score

            # Penalize outdated/conflicting documents and apply human feedback weighting
            status_multiplier = 1.0
            if doc.status == "outdated":
                status_multiplier = 0.45
            elif doc.status == "conflicting":
                status_multiplier = 0.70

            fb_factor = max(0.3, min(1.5, doc.feedback_score))
            final_score = raw_score * status_multiplier * fb_factor
            if final_score > 0.05:
                scored.append((final_score, doc))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        results: list[dict[str, Any]] = []
        for score, doc in scored[:limit]:
            results.append(
                {
                    "id": doc.id,
                    "doc_type": doc.doc_type,
                    "title": doc.title,
                    "content": doc.content,
                    "source_ref": doc.source_ref,
                    "status": doc.status,
                    "tags": doc.tags_json,
                    "feedback_score": doc.feedback_score,
                    "relevance_score": round(score, 3),
                    "warning": (
                        "OUTDATED_DOCUMENT: verify against newer rules."
                        if doc.status == "outdated"
                        else ("CONFLICTING_DOCUMENT: requires stakeholder reconciliation." if doc.status == "conflicting" else None)
                    ),
                }
            )
        return results

    def detect_duplicates(
        self,
        db: Session,
        *,
        org_id: int,
        query: str,
        exclude_issue_id: int | None = None,
        threshold: float = 0.65,
    ) -> list[dict[str, Any]]:
        issues = db.query(Issue).filter(Issue.org_id == org_id).all()
        q_tokens = {t for t in re.findall(r"[a-z0-9_]+", query.lower()) if len(t) >= 3}
        matches: list[dict[str, Any]] = []
        for issue in issues:
            if exclude_issue_id and issue.id == exclude_issue_id:
                continue
            target_text = f"{issue.title} {issue.description}"
            t_tokens = {t for t in re.findall(r"[a-z0-9_]+", target_text.lower()) if len(t) >= 3}
            containment = len(q_tokens & t_tokens) / max(1, len(q_tokens)) if q_tokens else 0.0
            overlap = _token_overlap_score(query, target_text)
            vec = cosine_similarity(
                compute_lightweight_embedding(query),
                compute_lightweight_embedding(target_text),
            )
            score = 0.45 * containment + 0.35 * vec + 0.20 * overlap
            if score >= threshold:
                matches.append(
                    {
                        "issue_id": issue.id,
                        "issue_key": issue.issue_key,
                        "title": issue.title,
                        "status": issue.status,
                        "current_type": issue.current_type,
                        "similarity": round(score, 3),
                    }
                )
        matches.sort(key=lambda m: m["similarity"], reverse=True)
        return matches[:3]

    def record_resolution_knowledge(
        self,
        db: Session,
        *,
        org_id: int,
        issue: Issue,
        root_cause: str,
        resolution_summary: str,
        source_ref: str,
    ) -> KnowledgeDocument:
        title = f"{issue.issue_key}: {issue.title[:160]}"
        content = f"Problem: {issue.description}\nRoot Cause: {root_cause}\nResolution: {resolution_summary}"
        doc = KnowledgeDocument(
            org_id=org_id,
            doc_type="resolved_bug",
            title=title,
            content=content,
            source_ref=source_ref,
            status="verified",
            tags_json=[issue.current_type, "resolved", issue.issue_key.lower()],
            embedding_json=compute_lightweight_embedding(f"{title} {content}"),
        )
        db.add(doc)
        db.flush()
        return doc

    def apply_human_feedback(
        self,
        db: Session,
        *,
        org_id: int,
        user_id: int,
        rating: str,
        correction_text: str,
        issue_id: int | None = None,
        knowledge_doc_id: int | None = None,
        classification_id: int | None = None,
    ) -> Feedback:
        fb = Feedback(
            org_id=org_id,
            user_id=user_id,
            issue_id=issue_id,
            knowledge_doc_id=knowledge_doc_id,
            classification_id=classification_id,
            rating=rating,
            correction_text=correction_text,
            applied_to_learning=True,
        )
        db.add(fb)
        if knowledge_doc_id:
            doc = db.query(KnowledgeDocument).filter(KnowledgeDocument.id == knowledge_doc_id).first()
            if doc:
                if rating == "helpful":
                    doc.feedback_score = min(1.5, round(doc.feedback_score + 0.15, 2))
                elif rating == "incorrect":
                    doc.feedback_score = max(0.2, round(doc.feedback_score - 0.35, 2))
                    doc.status = "conflicting"
                elif rating == "outdated":
                    doc.status = "outdated"
                    doc.feedback_score = max(0.3, round(doc.feedback_score - 0.25, 2))
        db.flush()
        return fb
