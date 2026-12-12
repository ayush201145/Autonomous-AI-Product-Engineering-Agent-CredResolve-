import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { CheckCircle2, Play, RotateCcw, ShieldAlert, XCircle } from "lucide-react";
import { StatusBadge } from "../components/StatusBadge";
import { useAuth } from "../context/AuthContext";
import { apiRequest } from "../lib/api";
import type { IssueDetail, IssueListItem } from "../types/api";

export function InvestigationPage() {
  const { issueId } = useParams();
  const navigate = useNavigate();
  const { hasPermission } = useAuth();

  const [issues, setIssues] = useState<IssueListItem[]>([]);
  const [detail, setDetail] = useState<IssueDetail | null>(null);
  const [validationNote, setValidationNote] = useState("");
  const [injectFailOnRerun, setInjectFailOnRerun] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadList = async () => {
    const res = await apiRequest<{ items: IssueListItem[] }>("/issues");
    setIssues(res.items);
    if (!issueId && res.items.length > 0) {
      navigate(`/investigations/${res.items[0].id}`, { replace: true });
    }
  };

  const loadDetail = async (id: string) => {
    const res = await apiRequest<IssueDetail>(`/issues/${id}`);
    setDetail(res);
  };

  useEffect(() => {
    loadList().catch((e) => setError(e.message));
  }, []);

  useEffect(() => {
    if (issueId) {
      loadDetail(issueId).catch((e) => setError(e.message));
    }
  }, [issueId]);

  const handleApproval = async (approvalId: number, decision: "approved" | "rejected") => {
    setBusy(true);
    setError(null);
    try {
      await apiRequest(`/approvals/${approvalId}/decide`, {
        method: "POST",
        body: JSON.stringify({ decision, note: `${decision} from Investigation Inspector` }),
      });
      if (issueId) await loadDetail(issueId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to submit decision");
    } finally {
      setBusy(false);
    }
  };

  const handleRerun = async () => {
    if (!issueId) return;
    setBusy(true);
    setError(null);
    try {
      await apiRequest(`/issues/${issueId}/reinvestigate`, {
        method: "POST",
        body: JSON.stringify({ failure_injection_mode: injectFailOnRerun ? "test_failure" : null }),
      });
      await loadDetail(issueId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to re-run investigation");
    } finally {
      setBusy(false);
    }
  };

  const handleValidate = async (passed: boolean) => {
    if (!issueId) return;
    setBusy(true);
    setError(null);
    try {
      await apiRequest(`/issues/${issueId}/validate`, {
        method: "POST",
        body: JSON.stringify({
          validation_passed: passed,
          note: validationNote.trim() || (passed ? "Confirmed fixed against ledger" : "Issue still reproduces"),
        }),
      });
      setValidationNote("");
      await loadDetail(issueId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Validation action failed");
    } finally {
      setBusy(false);
    }
  };

  const latestInv = detail?.investigations[0];

  return (
    <div className="space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Issue Investigation &amp; Sandbox Validation</h1>
          <p className="text-sm text-slate-500">
            Inspect root-cause hypotheses, log/SQL/code evidence, proposed diffs, pytest runs, and approval gates.
          </p>
        </div>
        <select
          value={issueId || ""}
          onChange={(e) => navigate(`/investigations/${e.target.value}`)}
          className="px-3 py-2 text-sm border border-slate-300 rounded bg-white"
        >
          <option value="" disabled>
            Select issue...
          </option>
          {issues.map((i) => (
            <option key={i.id} value={i.id}>
              {i.issue_key} — {i.title} ({i.status})
            </option>
          ))}
        </select>
      </div>

      {error && (
        <div className="p-2.5 rounded bg-rose-50 border border-rose-200 text-xs text-rose-700">{error}</div>
      )}

      {!detail ? (
        <div className="bg-white border border-slate-200 rounded-lg p-8 text-center text-sm text-slate-500">
          No issue selected yet. Create a request in the AI Workspace or Scenario Lab.
        </div>
      ) : (
        <div className="space-y-4">
          {/* Summary Header */}
          <div className="bg-white border border-slate-200 rounded-lg p-4 flex flex-col md:flex-row md:items-center justify-between gap-3">
            <div>
              <div className="flex items-center gap-2">
                <span className="font-mono text-xs font-semibold text-slate-500">{detail.issue.issue_key}</span>
                <StatusBadge value={detail.issue.current_type} />
                <StatusBadge value={detail.issue.status} />
              </div>
              <h2 className="text-base font-semibold text-slate-900 mt-1">{detail.issue.title}</h2>
              <p className="text-xs text-slate-600 mt-0.5">{detail.issue.description}</p>
            </div>
            {hasPermission("investigations:run") && (
              <div className="flex items-center gap-3 shrink-0">
                <label className="inline-flex items-center gap-1.5 text-xs text-slate-600">
                  <input
                    type="checkbox"
                    checked={injectFailOnRerun}
                    onChange={(e) => setInjectFailOnRerun(e.target.checked)}
                  />
                  Inject failure
                </label>
                <button
                  onClick={handleRerun}
                  disabled={busy}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-slate-900 text-white text-xs font-medium hover:bg-slate-800 disabled:opacity-50"
                >
                  <Play className="w-3.5 h-3.5" /> Re-run Investigation
                </button>
              </div>
            )}
          </div>

          {/* Expected vs Actual & Root Cause */}
          {latestInv && (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              <div className="bg-white border border-slate-200 rounded-lg p-4 space-y-3 text-xs">
                <div className="flex items-center justify-between">
                  <h3 className="text-sm font-semibold text-slate-900">Root Cause &amp; Hypotheses</h3>
                  <StatusBadge value={latestInv.status} />
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  <div className="p-2.5 rounded bg-slate-50 border border-slate-200">
                    <div className="font-semibold text-slate-700 mb-1">Expected Behavior</div>
                    <div className="text-slate-600">{latestInv.expected_behavior}</div>
                  </div>
                  <div className="p-2.5 rounded bg-slate-50 border border-slate-200">
                    <div className="font-semibold text-slate-700 mb-1">Actual Behavior</div>
                    <div className="text-slate-600">{latestInv.actual_behavior}</div>
                  </div>
                </div>
                <div className="p-2.5 rounded bg-indigo-50/50 border border-indigo-200">
                  <div className="font-semibold text-indigo-900">Root Cause Finding</div>
                  <div className="text-slate-800 mt-1">{latestInv.root_cause || "In progress"}</div>
                  {latestInv.pr_reference && (
                    <div className="mt-1 font-mono text-[11px] text-indigo-700">
                      Draft PR: {latestInv.pr_reference} ({latestInv.target_file})
                    </div>
                  )}
                </div>
                {latestInv.escalated_reason && (
                  <div className="p-2.5 rounded bg-rose-50 border border-rose-200 text-rose-800 flex items-start gap-2">
                    <ShieldAlert className="w-4 h-4 shrink-0 mt-0.5" />
                    <div>
                      <div className="font-semibold">Escalated to Engineering</div>
                      <div className="mt-0.5">{latestInv.escalated_reason}</div>
                    </div>
                  </div>
                )}
                <div className="space-y-1.5">
                  <div className="font-semibold text-slate-700">Investigation Timeline ({latestInv.attempt_count} attempt(s))</div>
                  {latestInv.hypotheses.map((h) => (
                    <div key={h.rank} className="flex items-center justify-between p-2 rounded border border-slate-200">
                      <span>
                        #{h.rank}: {h.hypothesis}
                      </span>
                      <StatusBadge value={h.status} />
                    </div>
                  ))}
                </div>
              </div>

              {/* Proposed Diff & Pytest Output */}
              <div className="bg-white border border-slate-200 rounded-lg p-4 space-y-3 text-xs">
                <div className="flex items-center justify-between">
                  <h3 className="text-sm font-semibold text-slate-900">Sandbox Patch &amp; Test Validation</h3>
                  {latestInv.test_exit_code !== null && (
                    <StatusBadge value={latestInv.test_exit_code === 0 ? "resolved" : "escalated"} />
                  )}
                </div>
                {latestInv.proposed_patch_diff && (
                  <div>
                    <div className="font-semibold text-slate-700 mb-1">Proposed Unified Diff</div>
                    <pre className="p-2.5 rounded bg-slate-900 text-emerald-300 text-[11px] overflow-x-auto max-h-48">
                      {latestInv.proposed_patch_diff}
                    </pre>
                  </div>
                )}
                {latestInv.test_output && (
                  <div>
                    <div className="font-semibold text-slate-700 mb-1">
                      Sandbox Command: <code className="text-indigo-700">{latestInv.test_command}</code> (exit{" "}
                      {latestInv.test_exit_code})
                    </div>
                    <pre className="p-2.5 rounded bg-slate-950 text-slate-100 text-[11px] overflow-x-auto max-h-56">
                      {latestInv.test_output}
                    </pre>
                  </div>
                )}
              </div>
            </div>
          )}

          {/* Approvals & Resolution Validation */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="bg-white border border-slate-200 rounded-lg p-4 space-y-3 text-xs">
              <h3 className="text-sm font-semibold text-slate-900">Human Approval Gates</h3>
              {detail.approvals.length === 0 ? (
                <div className="text-slate-500">No approvals requested for this issue.</div>
              ) : (
                detail.approvals.map((a) => (
                  <div key={a.id} className="p-3 rounded border border-slate-200 space-y-2">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-slate-800">{a.title}</span>
                      <StatusBadge value={a.status} />
                    </div>
                    <p className="text-slate-600">{a.description}</p>
                    {a.status === "pending" && (
                      <div className="flex gap-2">
                        <button
                          onClick={() => handleApproval(a.id, "approved")}
                          disabled={busy}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-emerald-600 text-white font-medium hover:bg-emerald-700"
                        >
                          <CheckCircle2 className="w-3.5 h-3.5" /> Approve
                        </button>
                        <button
                          onClick={() => handleApproval(a.id, "rejected")}
                          disabled={busy}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-rose-600 text-white font-medium hover:bg-rose-700"
                        >
                          <XCircle className="w-3.5 h-3.5" /> Reject
                        </button>
                      </div>
                    )}
                  </div>
                ))
              )}
            </div>

            {/* Ownership Validation / Reopen */}
            <div className="bg-white border border-slate-200 rounded-lg p-4 space-y-3 text-xs">
              <h3 className="text-sm font-semibold text-slate-900">Resolution Validation &amp; Reopening</h3>
              <input
                value={validationNote}
                onChange={(e) => setValidationNote(e.target.value)}
                placeholder="Validation evidence or reason to reopen..."
                className="w-full px-3 py-2 border border-slate-300 rounded text-xs"
              />
              <div className="flex gap-2">
                <button
                  onClick={() => handleValidate(true)}
                  disabled={busy || !hasPermission("issues:write")}
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded bg-emerald-600 text-white font-medium hover:bg-emerald-700 disabled:opacity-50"
                >
                  <CheckCircle2 className="w-3.5 h-3.5" /> Confirm Resolved
                </button>
                <button
                  onClick={() => handleValidate(false)}
                  disabled={busy || !hasPermission("issues:write")}
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded bg-amber-600 text-white font-medium hover:bg-amber-700 disabled:opacity-50"
                >
                  <RotateCcw className="w-3.5 h-3.5" /> Validation Failed (Reopen)
                </button>
              </div>
              {detail.issue.resolution_summary && (
                <div className="p-2 rounded bg-emerald-50 border border-emerald-200 text-emerald-900">
                  Resolution Summary: {detail.issue.resolution_summary}
                </div>
              )}
            </div>
          </div>

          {/* Evidence Collected */}
          <div className="bg-white border border-slate-200 rounded-lg p-4 space-y-3">
            <h3 className="text-sm font-semibold text-slate-900">
              Collected Evidence ({detail.evidence.length})
            </h3>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {detail.evidence.map((ev) => (
                <div key={ev.id} className="p-3 rounded border border-slate-200 space-y-1.5 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-slate-800">{ev.title}</span>
                    <StatusBadge value={ev.source_type} />
                  </div>
                  <div className="text-slate-500">{ev.summary}</div>
                  <pre className="p-2 rounded bg-slate-50 border border-slate-200 text-[11px] overflow-x-auto max-h-40">
                    {ev.raw_snippet}
                  </pre>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
