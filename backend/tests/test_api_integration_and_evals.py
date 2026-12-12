from __future__ import annotations

from tests.conftest import auth_headers_for


def test_full_api_bug_lifecycle_and_rbac_approvals(client) -> None:
    tc, session = client
    ops_h = auth_headers_for(session, "ops@credresolve.local")
    eng_h = auth_headers_for(session, "eng@credresolve.local")

    # 1. Ops submits ambiguous bug
    c_resp = tc.post(
        "/api/v1/conversations",
        headers=ops_h,
        json={
            "title": "Dashboard calculation discrepancy",
            "initial_message": "The collection dashboard is showing incorrect numbers.",
        },
    )
    assert c_resp.status_code == 201
    convo_id = c_resp.json()["conversation"]["id"]
    assert c_resp.json()["turn_result"]["workflow_stage"] == "gathering_context"

    # 2. Ops provides details
    m_resp = tc.post(
        f"/api/v1/conversations/{convo_id}/messages",
        headers=ops_h,
        json={"content": "Net collected shows 148500 instead of 123500 for 2026-12-12."},
    )
    assert m_resp.status_code == 200
    issue_id = m_resp.json()["issue_id"]
    assert m_resp.json()["issue_type"] == "bug"

    # 3. Inspect issue detail & approval
    issue_detail = tc.get(f"/api/v1/issues/{issue_id}", headers=eng_h).json()
    assert len(issue_detail["investigations"]) == 1
    assert issue_detail["investigations"][0]["test_exit_code"] == 0
    appr_id = issue_detail["approvals"][0]["id"]

    # 4. RBAC: Ops Analyst cannot approve code patch!
    forbidden = tc.post(
        f"/api/v1/approvals/{appr_id}/decide",
        headers=ops_h,
        json={"decision": "approved", "note": "Trying to bypass"},
    )
    assert forbidden.status_code == 403

    # 5. Engineer approves code patch -> issue moves to validating -> validate passes -> resolved!
    approved = tc.post(
        f"/api/v1/approvals/{appr_id}/decide",
        headers=eng_h,
        json={"decision": "approved", "note": "Verified diff and sandbox pytest pass"},
    )
    assert approved.status_code == 200
    assert approved.json()["issue_status"] == "validating"

    val_resp = tc.post(
        f"/api/v1/issues/{issue_id}/validate",
        headers=eng_h,
        json={"validation_passed": True, "note": "Ledger matches dashboard total at 123500"},
    )
    assert val_resp.status_code == 200
    assert val_resp.json()["status"] == "resolved"

    dash = tc.get("/api/v1/dashboard/summary", headers=ops_h).json()
    assert dash["counts"]["resolved_issues"] >= 1


def test_prd_conflict_blocks_approval_until_resolved(client) -> None:
    tc, session = client
    pm_h = auth_headers_for(session, "pm@credresolve.local")
    ops_h = auth_headers_for(session, "ops@credresolve.local")

    # Run Scenario 2 via dedicated endpoint
    s2 = tc.post("/api/v1/scenarios/scenario_2/run", headers=pm_h, json={"mode": "full"})
    assert s2.status_code == 200
    prd_id = s2.json()["latest_result"]["assistant_message"]["metadata"]["prd_id"]

    # Submit contradictory stakeholder input
    conflict_resp = tc.post(
        f"/api/v1/prds/{prd_id}/stakeholder-input",
        headers=ops_h,
        json={
            "stakeholder_name": "Regional Sales Director",
            "statement": "Auto-send WhatsApp messages immediately after 8 PM without agent review.",
        },
    )
    assert conflict_resp.status_code == 200
    assert conflict_resp.json()["conflict_detected"] is True
    assert conflict_resp.json()["prd_status"] == "conflict_detected"
    conflict_id = conflict_resp.json()["conflict"]["id"]

    # Trying to approve prd_signoff while conflict is open must fail with 409!
    approvals = tc.get("/api/v1/approvals?status=pending", headers=pm_h).json()["items"]
    prd_appr = next(a for a in approvals if a["prd_id"] == prd_id and a["approval_type"] == "prd_signoff")
    blocked_appr = tc.post(
        f"/api/v1/approvals/{prd_appr['id']}/decide",
        headers=pm_h,
        json={"decision": "approved", "note": "Try approving despite conflict"},
    )
    assert blocked_appr.status_code == 409

    # Ops analyst cannot resolve conflict (403); PM can resolve it (200)
    ops_res = tc.post(
        f"/api/v1/prds/{prd_id}/conflicts/{conflict_id}/resolve",
        headers=ops_h,
        json={"resolution_choice": "keep_a", "resolution_note": "Keep compliance"},
    )
    assert ops_res.status_code == 403

    pm_res = tc.post(
        f"/api/v1/prds/{prd_id}/conflicts/{conflict_id}/resolve",
        headers=pm_h,
        json={"resolution_choice": "keep_a", "resolution_note": "Compliance & agent review remain mandatory"},
    )
    assert pm_res.status_code == 200
    assert pm_res.json()["new_prd_version"] == 2
    assert pm_res.json()["prd_status"] == "pending_approval"

    # Now PRD signoff succeeds!
    ok_appr = tc.post(
        f"/api/v1/approvals/{prd_appr['id']}/decide",
        headers=pm_h,
        json={"decision": "approved", "note": "Approved after conflict resolution"},
    )
    assert ok_appr.status_code == 200


def test_scenarios_3_5_custom_failure_injection_and_knowledge(client) -> None:
    tc, session = client
    admin_h = auth_headers_for(session, "admin@credresolve.local")
    eng_h = auth_headers_for(session, "eng@credresolve.local")

    # Scenario 3: Compliance reclassification
    s3 = tc.post("/api/v1/scenarios/scenario_3/run", headers=eng_h, json={"mode": "full"})
    assert s3.status_code == 200
    assert s3.json()["latest_result"]["issue_type"] == "config_or_ops"

    # Compliance override approval cannot be approved by Engineer (403)
    apprs = tc.get("/api/v1/approvals?status=pending", headers=eng_h).json()["items"]
    comp_appr = next(a for a in apprs if a["approval_type"] == "compliance_override")
    assert tc.post(f"/api/v1/approvals/{comp_appr['id']}/decide", headers=eng_h, json={"decision": "approved"}).status_code == 403

    # Scenario 5: Failed autonomous resolution -> escalation
    s5 = tc.post("/api/v1/scenarios/scenario_5/run", headers=eng_h, json={"mode": "full"})
    assert s5.status_code == 200
    assert s5.json()["latest_result"]["issue_status"] == "escalated"

    # Custom evaluator-injected failure on otherwise fixable bug
    custom = tc.post(
        "/api/v1/scenarios/custom-eval",
        headers=eng_h,
        json={
            "title": "Unseen injected failure check",
            "initial_prompt": "Collection dashboard net collected is wrong for 2026-12-12, please check logs now.",
            "failure_injection_mode": "test_failure",
        },
    )
    assert custom.status_code == 200
    assert custom.json()["latest_result"]["issue_status"] == "escalated"

    # Knowledge metadata filter + feedback
    kb_verified = tc.get("/api/v1/knowledge?q=calling&include_outdated=false", headers=eng_h).json()["items"]
    assert all(d["status"] != "outdated" for d in kb_verified)
    first_doc_id = kb_verified[0]["id"]
    fb = tc.post(
        "/api/v1/knowledge/feedback",
        headers=eng_h,
        json={"knowledge_doc_id": first_doc_id, "rating": "helpful", "correction_text": "Verified accurate"},
    )
    assert fb.status_code == 201

    # Admin RBAC, provider config, audit logs, and AI evaluation suite
    assert tc.get("/api/v1/admin/users", headers=eng_h).status_code == 403
    prov = tc.put(
        "/api/v1/admin/provider",
        headers=admin_h,
        json={
            "provider": "openai",
            "model": "gpt-4o-mini",
            "allow_local_fallback": True,
            "api_key": "sk-test-never-exposed",
        },
    )
    assert prov.status_code == 200
    assert "sk-test-never-exposed" not in str(prov.json())

    # Reset back to local_adapter and clear runtime key cleanly
    from app.llm.providers import set_runtime_api_key

    set_runtime_api_key("openai", "")
    tc.put(
        "/api/v1/admin/provider",
        headers=admin_h,
        json={"provider": "local_adapter", "model": "deterministic-agent-v1", "allow_local_fallback": True},
    )

    eval_resp = tc.post("/api/v1/admin/evaluations/run", headers=admin_h)
    assert eval_resp.status_code == 200
    metrics = eval_resp.json()["metrics"]
    assert metrics["classification_correctness"] == 1.0
    assert metrics["duplicate_detection_accuracy"] == 1.0
    assert metrics["hallucination_rate"] == 0.0
    assert metrics["escalation_correctness"] == 1.0
    assert metrics["conflict_preservation_pass"] is True
    assert metrics["workflow_completion_rate"] == 1.0

    audits = tc.get("/api/v1/admin/audit-logs", headers=admin_h).json()
    assert audits["total"] >= 5
