from __future__ import annotations

import hashlib
import math
import re
from collections import Counter

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import ROLE_PERMISSIONS, hash_password
from app.models.entities import (
    KnowledgeDocument,
    Organization,
    ProviderConfig,
    Role,
    User,
)

VOCAB_DIM = 64


def compute_lightweight_embedding(text: str) -> list[float]:
    """Deterministic local 64-dim hashed bag-of-words embedding for offline vector similarity."""
    vec = [0.0] * VOCAB_DIM
    tokens = re.findall(r"[a-z0-9_]+", text.lower())
    if not tokens:
        return vec
    counts = Counter(tokens)
    for tok, freq in counts.items():
        digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=4).digest()
        idx = int.from_bytes(digest, "little") % VOCAB_DIM
        vec[idx] += float(freq)
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [round(v / norm, 6) for v in vec]


def seed_initial_data(db: Session) -> None:
    """Idempotently seed default organization, RBAC roles, demo accounts, and knowledge docs."""
    org = db.query(Organization).filter(Organization.slug == "credresolve-ops").first()
    if org is None:
        org = Organization(name="CredResolve Operations", slug="credresolve-ops")
        db.add(org)
        db.flush()

    roles_by_name: dict[str, Role] = {}
    role_descriptions = {
        "ops_analyst": "Business & operations analyst reporting bugs and reviewing PRDs",
        "product_manager": "Product manager owning PRDs, conflict resolution, and tickets",
        "engineer": "Software engineer running investigations, sandbox patches, and PR reviews",
        "admin": "Platform administrator managing roles, AI providers, and audit logs",
    }
    for name, perms in ROLE_PERMISSIONS.items():
        role = db.query(Role).filter(Role.name == name).first()
        if role is None:
            role = Role(name=name, description=role_descriptions[name], permissions_json=perms)
            db.add(role)
            db.flush()
        roles_by_name[name] = role

    default_users = [
        ("ops@credresolve.local", "Aarav Mehta (Ops Analyst)", "ops_analyst", "OpsDemo@2026"),
        ("pm@credresolve.local", "Priya Nair (Product Manager)", "product_manager", "PmDemo@2026"),
        ("eng@credresolve.local", "Rohan Verma (Senior Engineer)", "engineer", "EngDemo@2026"),
        ("admin@credresolve.local", "Maya Kapoor (Platform Admin)", "admin", "AdminDemo@2026"),
    ]
    for email, full_name, role_name, raw_pw in default_users:
        existing = db.query(User).filter(User.email == email).first()
        if existing is None:
            db.add(
                User(
                    org_id=org.id,
                    role_id=roles_by_name[role_name].id,
                    email=email,
                    full_name=full_name,
                    hashed_password=hash_password(raw_pw),
                    is_active=True,
                )
            )

    prov_cfg = db.query(ProviderConfig).filter(ProviderConfig.org_id == org.id).first()
    if prov_cfg is None:
        db.add(
            ProviderConfig(
                org_id=org.id,
                provider=settings.LLM_PROVIDER,
                model=settings.LLM_MODEL,
                allow_local_fallback=settings.ALLOW_LOCAL_FALLBACK,
                temperature=0.1,
                max_tokens=4096,
            )
        )
    elif prov_cfg.updated_by_id is None:
        # Keep un-customized DB config synced with .env settings on restart
        prov_cfg.provider = settings.LLM_PROVIDER
        prov_cfg.model = settings.LLM_MODEL
        prov_cfg.allow_local_fallback = settings.ALLOW_LOCAL_FALLBACK

    seed_docs = [
        {
            "doc_type": "business_rule",
            "title": "RBI/TRAI Outbound Calling Window (09:00 - 19:00 IST)",
            "content": (
                "Policy RBI-TRAI-2024-CALLING-HOURS strictly prohibits outbound debt collection calls "
                "before 09:00 IST or at/after 19:00 IST (7:00 PM). Any request asking to remove the 7 PM "
                "dialer restriction is NOT a software bug; it is a mandatory regulatory compliance safeguard. "
                "Exceptions require explicit Compliance Officer + Admin approval."
            ),
            "source_ref": "sample_app/config/compliance_rules.json",
            "status": "verified",
            "tags": ["dialer", "compliance", "7pm", "19:00", "rbi", "trai", "calling_hours"],
        },
        {
            "doc_type": "resolved_bug",
            "title": "RES-042: Dashboard Total Mismatch Caused by Pending Fee Rounding",
            "content": (
                "Historical resolution: Collection dashboard totals drifted by Rs. 120 because float rounding "
                "occurred per transaction rather than at aggregation time. Fixed in collections.py by rounding "
                "final summary outputs to 2 decimal places."
            ),
            "source_ref": "git:commit/legacy-res-042",
            "status": "verified",
            "tags": ["collection", "dashboard", "numbers", "rounding", "reconciliation"],
        },
        {
            "doc_type": "product_doc",
            "title": "CredCollect Ops Architecture & Existing Capabilities",
            "content": (
                "CredCollect Ops currently includes: (1) Collection Dashboard summary & agent breakdown API, "
                "(2) Outbound Dialer with DND and 09:00-19:00 IST compliance gate, (3) WhatsApp payment reminder "
                "dispatcher (currently using legacy v1 template pending Meta v2_verified rollout), and "
                "(4) CSV Report Exporter. No AI call summarization or next-best-action engine exists yet."
            ),
            "source_ref": "sample_app/README.md",
            "status": "verified",
            "tags": ["architecture", "dialer", "productivity", "whatsapp", "reports", "collections"],
        },
        {
            "doc_type": "business_rule",
            "title": "Legacy Calling Policy (2022 Draft — Superseded)",
            "content": (
                "Outdated 2022 draft allowing outbound calls until 20:30 IST during quarter-end drives. "
                "Superseded by RBI-TRAI-2024-CALLING-HOURS (strict 19:00 IST cutoff)."
            ),
            "source_ref": "docs/archive/policy_2022.md",
            "status": "outdated",
            "tags": ["dialer", "calling_hours", "outdated", "20:30"],
        },
        {
            "doc_type": "historical_prd",
            "title": "PRD-018: WhatsApp Payment Reminders & Quiet Hours Policy",
            "content": (
                "Approved decision: All automated customer WhatsApp payment reminders must enforce quiet hours "
                "(no outbound messages between 19:00 and 09:00 IST), require explicit customer opt-in, and deduplicate "
                "per account per day. Meta gateway migration to v2_verified template requires compliance sign-off."
            ),
            "source_ref": "prds/historical/PRD-018",
            "status": "verified",
            "tags": ["whatsapp", "quiet_hours", "opt_in", "prd", "compliance"],
        },
    ]

    for doc_data in seed_docs:
        existing_doc = (
            db.query(KnowledgeDocument)
            .filter(KnowledgeDocument.org_id == org.id, KnowledgeDocument.title == doc_data["title"])
            .first()
        )
        if existing_doc is None:
            db.add(
                KnowledgeDocument(
                    org_id=org.id,
                    doc_type=doc_data["doc_type"],
                    title=doc_data["title"],
                    content=doc_data["content"],
                    source_ref=doc_data["source_ref"],
                    status=doc_data["status"],
                    tags_json=doc_data["tags"],
                    embedding_json=compute_lightweight_embedding(
                        f"{doc_data['title']} {doc_data['content']} {' '.join(doc_data['tags'])}"
                    ),
                )
            )

    db.commit()
