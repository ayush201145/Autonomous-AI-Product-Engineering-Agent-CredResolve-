import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { CheckCircle2, XCircle } from "lucide-react";
import { StatusBadge } from "../components/StatusBadge";
import { apiRequest } from "../lib/api";
import type { ApprovalItem, IssueListItem } from "../types/api";

export function WorkflowsPage() {
  const [issues, setIssues] = useState<IssueListItem[]>([]);
  const [approvals, setApprovals] = useState<ApprovalItem[]>([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [error, setError] = useState<string | null>(null);

  const loadAll = async () => {
    const params = new URLSearchParams();
    if (statusFilter) params.set("status", statusFilter);
    if (typeFilter) params.set("issue_type", typeFilter);
    const [issRes, appRes] = await Promise.all([
      apiRequest<{ items: IssueListItem[] }>(`/issues?${params.toString()}`),
      apiRequest<{ items: ApprovalItem[] }>("/approvals?status=pending"),
    ]);
    setIssues(issRes.items);
    setApprovals(appRes.items);
  };

  useEffect(() => {
    loadAll().catch((e) => setError(e.message));
  }, [statusFilter, typeFilter]);

  const handleApproval = async (id: number, decision: "approved" | "rejected") => {
    setError(null);
    try {
      await apiRequest(`/approvals/${id}/decide`, {
        method: "POST",
        body: JSON.stringify({ decision, note: `${decision} from Workflow Management` }),
      });
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Approval action failed");
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">Workflow &amp; Ownership Management</h1>
        <p className="text-sm text-slate-500">
          Track issue ownership, blockers, follow-ups, and pending human-in-the-loop approvals.
        </p>
      </div>

      {error && (
        <div className="p-2.5 rounded bg-rose-50 border border-rose-200 text-xs text-rose-700">{error}</div>
      )}

      {/* Pending Approvals Queue */}
      <div className="bg-white border border-slate-200 rounded-lg p-4 space-y-3">
        <h2 className="text-sm font-semibold text-slate-900">
          Pending Human Approvals ({approvals.length})
        </h2>
        {approvals.length === 0 ? (
          <div className="text-xs text-slate-500">No pending approvals.</div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {approvals.map((a) => (
              <div key={a.id} className="p-3 rounded border border-slate-200 space-y-2 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-slate-900">{a.title}</span>
                  <StatusBadge value={a.approval_type} />
                </div>
                <p className="text-slate-600">{a.description}</p>
                <div className="text-[11px] text-slate-500">
                  Required permission: <span className="font-mono">{a.required_permission}</span>
                </div>
                <div className="flex gap-2 pt-1">
                  <button
                    onClick={() => handleApproval(a.id, "approved")}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-emerald-600 text-white font-medium hover:bg-emerald-700"
                  >
                    <CheckCircle2 className="w-3.5 h-3.5" /> Approve
                  </button>
                  <button
                    onClick={() => handleApproval(a.id, "rejected")}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-rose-600 text-white font-medium hover:bg-rose-700"
                  >
                    <XCircle className="w-3.5 h-3.5" /> Reject
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Issue Table */}
      <div className="bg-white border border-slate-200 rounded-lg p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-sm font-semibold text-slate-900">Tracked Issues ({issues.length})</h2>
          <div className="flex gap-2 text-xs">
            <select
              value={typeFilter}
              onChange={(e) => setTypeFilter(e.target.value)}
              className="px-2.5 py-1.5 border border-slate-300 rounded bg-white"
            >
              <option value="">All Categories</option>
              <option value="bug">Bug</option>
              <option value="new_feature">New Feature</option>
              <option value="enhancement">Enhancement</option>
              <option value="config_or_ops">Config / Ops</option>
              <option value="duplicate">Duplicate</option>
            </select>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="px-2.5 py-1.5 border border-slate-300 rounded bg-white"
            >
              <option value="">All Statuses</option>
              <option value="investigating">Investigating</option>
              <option value="awaiting_approval">Awaiting Approval</option>
              <option value="escalated">Escalated</option>
              <option value="validating">Validating</option>
              <option value="reopened">Reopened</option>
              <option value="resolved">Resolved</option>
            </select>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-200 text-slate-500">
              <tr>
                <th className="py-2 pr-3">Key</th>
                <th className="py-2 pr-3">Title</th>
                <th className="py-2 pr-3">Category</th>
                <th className="py-2 pr-3">Status</th>
                <th className="py-2 pr-3">Blockers</th>
                <th className="py-2">Links</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {issues.map((i) => (
                <tr key={i.id} className="hover:bg-slate-50">
                  <td className="py-2.5 pr-3 font-mono font-semibold text-indigo-700">{i.issue_key}</td>
                  <td className="py-2.5 pr-3 font-medium text-slate-900">{i.title}</td>
                  <td className="py-2.5 pr-3">
                    <StatusBadge value={i.current_type} />
                  </td>
                  <td className="py-2.5 pr-3">
                    <StatusBadge value={i.status} />
                  </td>
                  <td className="py-2.5 pr-3 text-slate-500">
                    {i.blockers.length > 0 ? i.blockers.join("; ") : "—"}
                  </td>
                  <td className="py-2.5 space-x-2">
                    <Link to={`/investigations/${i.id}`} className="text-indigo-600 hover:underline">
                      Inspect
                    </Link>
                    {i.conversation_id && (
                      <Link to={`/workspace/${i.conversation_id}`} className="text-slate-600 hover:underline">
                        Chat
                      </Link>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
