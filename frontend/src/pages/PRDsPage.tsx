import { useEffect, useState, type FormEvent } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { AlertOctagon, CheckCircle2, History, PlusCircle } from "lucide-react";
import { StatusBadge } from "../components/StatusBadge";
import { useAuth } from "../context/AuthContext";
import { apiRequest } from "../lib/api";
import type { PRDDetail, PRDListItem } from "../types/api";

export function PRDsPage() {
  const { prdId } = useParams();
  const navigate = useNavigate();
  const { hasPermission } = useAuth();

  const [prds, setPrds] = useState<PRDListItem[]>([]);
  const [detail, setDetail] = useState<PRDDetail | null>(null);
  const [stakeholderName, setStakeholderName] = useState("VP Sales");
  const [statement, setStatement] = useState("");
  const [resolutionNote, setResolutionNote] = useState("");
  const [mergedText, setMergedText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadList = async () => {
    const res = await apiRequest<{ items: PRDListItem[] }>("/prds");
    setPrds(res.items);
    if (!prdId && res.items.length > 0) {
      navigate(`/prds/${res.items[0].id}`, { replace: true });
    }
  };

  const loadDetail = async (id: string) => {
    const res = await apiRequest<PRDDetail>(`/prds/${id}`);
    setDetail(res);
  };

  useEffect(() => {
    loadList().catch((e) => setError(e.message));
  }, []);

  useEffect(() => {
    if (prdId) {
      loadDetail(prdId).catch((e) => setError(e.message));
    }
  }, [prdId]);

  const handleStakeholderInput = async (e: FormEvent) => {
    e.preventDefault();
    if (!prdId || !statement.trim()) return;
    setBusy(true);
    setError(null);
    try {
      await apiRequest(`/prds/${prdId}/stakeholder-input`, {
        method: "POST",
        body: JSON.stringify({ stakeholder_name: stakeholderName, statement }),
      });
      setStatement("");
      await loadDetail(prdId);
      await loadList();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to submit stakeholder requirement");
    } finally {
      setBusy(false);
    }
  };

  const handleResolveConflict = async (conflictId: number, choice: "keep_a" | "accept_b" | "merge") => {
    if (!prdId) return;
    setBusy(true);
    setError(null);
    try {
      await apiRequest(`/prds/${prdId}/conflicts/${conflictId}/resolve`, {
        method: "POST",
        body: JSON.stringify({
          resolution_choice: choice,
          merged_statement: choice === "merge" ? mergedText : null,
          resolution_note: resolutionNote.trim() || `Resolved via ${choice}`,
        }),
      });
      setResolutionNote("");
      setMergedText("");
      await loadDetail(prdId);
      await loadList();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to resolve conflict");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Product Requirements (PRDs)</h1>
          <p className="text-sm text-slate-500">
            Structured PRDs, acceptance criteria, conflict protection, revision history, and engineering tickets.
          </p>
        </div>
        <select
          value={prdId || ""}
          onChange={(e) => navigate(`/prds/${e.target.value}`)}
          className="px-3 py-2 text-sm border border-slate-300 rounded bg-white"
        >
          <option value="" disabled>
            Select PRD...
          </option>
          {prds.map((p) => (
            <option key={p.id} value={p.id}>
              v{p.current_version} — {p.title} ({p.status})
            </option>
          ))}
        </select>
      </div>

      {error && (
        <div className="p-2.5 rounded bg-rose-50 border border-rose-200 text-xs text-rose-700">{error}</div>
      )}

      {!detail ? (
        <div className="bg-white border border-slate-200 rounded-lg p-8 text-center text-sm text-slate-500">
          No PRDs generated yet. Run Scenario 2 or submit a feature request in the AI Workspace.
        </div>
      ) : (
        <div className="space-y-4">
          {/* Header */}
          <div className="bg-white border border-slate-200 rounded-lg p-4 flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="flex items-center gap-2">
                <span className="font-mono text-xs text-slate-500">{detail.prd.issue_key}</span>
                <span className="font-mono text-xs px-2 py-0.5 rounded bg-slate-100 text-slate-700">
                  v{detail.prd.current_version}
                </span>
                <StatusBadge value={detail.prd.status} />
              </div>
              <h2 className="text-base font-semibold text-slate-900 mt-1">{detail.prd.title}</h2>
            </div>
          </div>

          {/* Active Conflicts Banner */}
          {detail.conflicts.some((c) => c.status === "open") && (
            <div className="bg-rose-50 border border-rose-200 rounded-lg p-4 space-y-3">
              <div className="flex items-center gap-2 text-rose-800 font-semibold text-sm">
                <AlertOctagon className="w-4 h-4" /> Stakeholder Requirement Conflict Detected (Silent Overwrite Blocked)
              </div>
              {detail.conflicts
                .filter((c) => c.status === "open")
                .map((c) => (
                  <div key={c.id} className="bg-white border border-rose-200 rounded p-3 space-y-2.5 text-xs">
                    <div className="font-medium text-slate-700">
                      Field: <span className="font-mono">{c.conflict_field}</span> — {c.explanation}
                    </div>
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                      <div className="p-2.5 rounded bg-slate-50 border border-slate-200">
                        <div className="font-semibold text-slate-800 mb-1">Position A ({c.stakeholder_a})</div>
                        <div className="text-slate-700">"{c.statement_a}"</div>
                      </div>
                      <div className="p-2.5 rounded bg-amber-50 border border-amber-200">
                        <div className="font-semibold text-amber-900 mb-1">Position B ({c.stakeholder_b})</div>
                        <div className="text-amber-950">"{c.statement_b}"</div>
                      </div>
                    </div>
                    {hasPermission("conflicts:resolve") ? (
                      <div className="space-y-2 pt-1">
                        <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                          <input
                            value={resolutionNote}
                            onChange={(e) => setResolutionNote(e.target.value)}
                            placeholder="Decision rationale (required for audit)..."
                            className="px-2.5 py-1.5 border border-slate-300 rounded text-xs"
                          />
                          <input
                            value={mergedText}
                            onChange={(e) => setMergedText(e.target.value)}
                            placeholder="Optional merged statement if choosing Merge..."
                            className="px-2.5 py-1.5 border border-slate-300 rounded text-xs"
                          />
                        </div>
                        <div className="flex flex-wrap gap-2">
                          <button
                            onClick={() => handleResolveConflict(c.id, "keep_a")}
                            disabled={busy}
                            className="px-3 py-1.5 rounded bg-slate-800 text-white font-medium hover:bg-slate-700"
                          >
                            Keep A (Preserve Existing)
                          </button>
                          <button
                            onClick={() => handleResolveConflict(c.id, "accept_b")}
                            disabled={busy}
                            className="px-3 py-1.5 rounded bg-amber-600 text-white font-medium hover:bg-amber-700"
                          >
                            Accept B (New Revision)
                          </button>
                          <button
                            onClick={() => handleResolveConflict(c.id, "merge")}
                            disabled={busy}
                            className="px-3 py-1.5 rounded bg-indigo-600 text-white font-medium hover:bg-indigo-700"
                          >
                            Merge Both
                          </button>
                        </div>
                      </div>
                    ) : (
                      <div className="text-slate-500 italic">
                        Requires Product Manager or Admin role to resolve conflicts.
                      </div>
                    )}
                  </div>
                ))}
            </div>
          )}

          {/* Main PRD Sections */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 text-xs">
            <div className="lg:col-span-2 bg-white border border-slate-200 rounded-lg p-4 space-y-4">
              <section>
                <h3 className="font-semibold text-slate-900 text-sm mb-1">Business Problem &amp; Impact</h3>
                <p className="text-slate-700">{detail.prd.business_problem}</p>
                <p className="text-indigo-700 font-medium mt-1">Impact: {detail.prd.business_impact}</p>
              </section>

              <section>
                <h3 className="font-semibold text-slate-900 text-sm mb-1">Proposed Solution</h3>
                <p className="text-slate-700">{detail.prd.proposed_solution}</p>
              </section>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <section>
                  <h3 className="font-semibold text-slate-900 mb-1">Functional Requirements</h3>
                  <ul className="list-disc pl-4 space-y-1 text-slate-700">
                    {detail.prd.requirements.map((r, i) => (
                      <li key={i}>{r}</li>
                    ))}
                  </ul>
                </section>
                <section>
                  <h3 className="font-semibold text-slate-900 mb-1">Acceptance Criteria</h3>
                  <ul className="list-disc pl-4 space-y-1 text-slate-700">
                    {detail.prd.acceptance_criteria.map((a, i) => (
                      <li key={i}>{a}</li>
                    ))}
                  </ul>
                </section>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <section>
                  <h3 className="font-semibold text-slate-900 mb-1">Alternative Solutions Considered</h3>
                  <ul className="list-disc pl-4 space-y-1 text-slate-700">
                    {detail.prd.alternative_solutions.map((a, i) => (
                      <li key={i}>{a}</li>
                    ))}
                  </ul>
                </section>
                <section>
                  <h3 className="font-semibold text-slate-900 mb-1">Edge Cases &amp; Dependencies</h3>
                  <ul className="list-disc pl-4 space-y-1 text-slate-700">
                    {detail.prd.edge_cases.map((e, i) => (
                      <li key={i}>{e}</li>
                    ))}
                  </ul>
                </section>
              </div>

              <section>
                <h3 className="font-semibold text-slate-900 mb-1">Measurable Success Metrics</h3>
                <ul className="list-disc pl-4 space-y-1 text-emerald-800">
                  {detail.prd.success_metrics.map((m, i) => (
                    <li key={i}>{m}</li>
                  ))}
                </ul>
              </section>
            </div>

            {/* Right Column: Stakeholder Input, Tickets, Revision History */}
            <div className="space-y-4">
              <form
                onSubmit={handleStakeholderInput}
                className="bg-white border border-slate-200 rounded-lg p-4 space-y-2.5"
              >
                <div className="font-semibold text-slate-900 text-sm flex items-center gap-1.5">
                  <PlusCircle className="w-4 h-4 text-indigo-600" /> Add Stakeholder Requirement
                </div>
                <input
                  value={stakeholderName}
                  onChange={(e) => setStakeholderName(e.target.value)}
                  placeholder="Stakeholder name"
                  className="w-full px-2.5 py-1.5 border border-slate-300 rounded"
                />
                <textarea
                  rows={3}
                  value={statement}
                  onChange={(e) => setStatement(e.target.value)}
                  placeholder='e.g. "Auto-send WhatsApp messages immediately after 8 PM without agent review."'
                  className="w-full px-2.5 py-1.5 border border-slate-300 rounded"
                />
                <button
                  type="submit"
                  disabled={busy}
                  className="w-full py-1.5 px-3 rounded bg-indigo-600 text-white font-medium hover:bg-indigo-700 disabled:opacity-50"
                >
                  Submit Stakeholder Input
                </button>
              </form>

              <div className="bg-white border border-slate-200 rounded-lg p-4 space-y-2">
                <div className="font-semibold text-slate-900 text-sm">
                  Engineering Tickets ({detail.tickets.length})
                </div>
                {detail.tickets.map((t) => (
                  <div key={t.id} className="p-2 rounded border border-slate-200 flex items-start justify-between gap-2">
                    <div>
                      <div className="font-mono text-[11px] text-indigo-700 font-semibold">{t.ticket_key}</div>
                      <div className="text-slate-800">{t.title}</div>
                    </div>
                    <StatusBadge value={t.status} />
                  </div>
                ))}
              </div>

              <div className="bg-white border border-slate-200 rounded-lg p-4 space-y-2">
                <div className="font-semibold text-slate-900 text-sm flex items-center gap-1.5">
                  <History className="w-4 h-4 text-slate-500" /> Revision History
                </div>
                {detail.revisions.map((r) => (
                  <div key={r.id} className="p-2 rounded border border-slate-200 space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="font-mono font-semibold">v{r.version}</span>
                      {r.was_approved && (
                        <span className="inline-flex items-center gap-1 text-emerald-700 font-medium">
                          <CheckCircle2 className="w-3 h-3" /> Approved
                        </span>
                      )}
                    </div>
                    <div className="text-slate-600">{r.change_summary}</div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
