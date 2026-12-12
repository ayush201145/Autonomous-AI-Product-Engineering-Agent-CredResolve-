import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowRight, FlaskConical, PlusCircle } from "lucide-react";
import { apiRequest } from "../lib/api";
import type { DashboardSummary } from "../types/api";

export function DashboardPage() {
  const navigate = useNavigate();
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [quickPrompt, setQuickPrompt] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const loadSummary = () => {
    apiRequest<DashboardSummary>("/dashboard/summary")
      .then(setSummary)
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to load dashboard"));
  };

  useEffect(() => {
    loadSummary();
  }, []);

  const handleQuickSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!quickPrompt.trim()) return;
    setSubmitting(true);
    try {
      const res = await apiRequest<{ conversation: { id: number } }>("/conversations", {
        method: "POST",
        body: JSON.stringify({
          title: quickPrompt.trim().slice(0, 80),
          initial_message: quickPrompt.trim(),
        }),
      });
      navigate(`/workspace/${res.conversation.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to submit request");
    } finally {
      setSubmitting(false);
    }
  };

  const counts = summary?.counts;
  const kpis = [
    { label: "Open Requests", value: counts?.open_requests ?? 0, tone: "text-slate-900" },
    { label: "Bugs", value: counts?.bugs ?? 0, tone: "text-red-700" },
    { label: "Feature Requests", value: counts?.feature_requests ?? 0, tone: "text-indigo-700" },
    { label: "Pending Approvals", value: counts?.pending_approvals ?? 0, tone: "text-amber-700" },
    { label: "Investigating / Escalated", value: counts?.under_investigation_or_escalated ?? 0, tone: "text-blue-700" },
    { label: "Resolved Issues", value: counts?.resolved_issues ?? 0, tone: "text-emerald-700" },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Engineering Operations Dashboard</h1>
          <p className="text-sm text-slate-500">
            Natural-language intake, autonomous investigation, PRD governance, and resolution tracking.
          </p>
        </div>
        <Link
          to="/scenarios"
          className="inline-flex items-center gap-1.5 px-3 py-2 rounded bg-slate-900 text-white text-xs font-medium hover:bg-slate-800"
        >
          <FlaskConical className="w-3.5 h-3.5" />
          Open Scenario Lab
        </Link>
      </div>

      {error && (
        <div className="p-3 rounded bg-rose-50 border border-rose-200 text-xs text-rose-700">{error}</div>
      )}

      {/* Quick Intake */}
      <form
        onSubmit={handleQuickSubmit}
        className="bg-white border border-slate-200 rounded-lg p-4 space-y-2.5"
      >
        <label className="block text-xs font-semibold text-slate-700 uppercase tracking-wide">
          Report a Problem or Request a Capability
        </label>
        <div className="flex flex-col sm:flex-row gap-2">
          <input
            value={quickPrompt}
            onChange={(e) => setQuickPrompt(e.target.value)}
            placeholder='e.g. "The collection dashboard is showing incorrect numbers." or "We need AI to improve agent productivity."'
            className="flex-1 px-3 py-2 text-sm border border-slate-300 rounded focus:outline-none focus:border-indigo-500"
          />
          <button
            type="submit"
            disabled={submitting}
            className="inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded bg-indigo-600 hover:bg-indigo-700 text-white text-sm font-medium disabled:opacity-50"
          >
            <PlusCircle className="w-4 h-4" />
            {submitting ? "Routing..." : "Start AI Intake"}
          </button>
        </div>
      </form>

      {/* KPI Grid */}
      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3">
        {kpis.map((k) => (
          <div key={k.label} className="bg-white border border-slate-200 rounded-lg p-4">
            <div className="text-xs text-slate-500 font-medium">{k.label}</div>
            <div className={`text-2xl font-semibold mt-1 ${k.tone}`}>{k.value}</div>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        {/* Recent Activity */}
        <div className="lg:col-span-2 bg-white border border-slate-200 rounded-lg p-4">
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-sm font-semibold text-slate-900">Recent Audit &amp; Workflow Activity</h2>
            <Link to="/workflows" className="text-xs text-indigo-600 hover:underline inline-flex items-center gap-1">
              Manage Workflows <ArrowRight className="w-3 h-3" />
            </Link>
          </div>
          {!summary?.recent_activity.length ? (
            <div className="text-sm text-slate-500 py-6 text-center">
              No workflow activity yet. Submit a request above or run a scenario in the Scenario Lab.
            </div>
          ) : (
            <div className="divide-y divide-slate-100">
              {summary.recent_activity.map((ev) => (
                <div key={ev.id} className="py-2.5 flex items-start justify-between gap-3 text-xs">
                  <div>
                    <span className="font-mono font-medium text-slate-800">{ev.action}</span>
                    <span className="text-slate-500 ml-2">
                      on {ev.entity_type} #{ev.entity_id}
                    </span>
                    <div className="text-slate-500 mt-0.5 truncate max-w-md">
                      {JSON.stringify(ev.details)}
                    </div>
                  </div>
                  <span className="text-[11px] text-slate-400 uppercase shrink-0">{ev.actor_role}</span>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* AI Telemetry & Governance Summary */}
        <div className="bg-white border border-slate-200 rounded-lg p-4 space-y-4">
          <h2 className="text-sm font-semibold text-slate-900">AI Telemetry &amp; Governance</h2>
          <dl className="space-y-2.5 text-xs">
            <div className="flex justify-between">
              <dt className="text-slate-500">Agent Executions</dt>
              <dd className="font-medium text-slate-900">{summary?.ai_telemetry.total_agent_runs ?? 0}</dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-500">Tokens (Prompt / Completion)</dt>
              <dd className="font-medium text-slate-900">
                {summary?.ai_telemetry.prompt_tokens ?? 0} / {summary?.ai_telemetry.completion_tokens ?? 0}
              </dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-500">Estimated LLM Cost</dt>
              <dd className="font-medium text-slate-900">
                ${(summary?.ai_telemetry.estimated_cost_usd ?? 0).toFixed(4)}
              </dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-500">Avg Agent Latency</dt>
              <dd className="font-medium text-slate-900">{summary?.ai_telemetry.avg_latency_ms ?? 0} ms</dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-500">Open PRD Conflicts</dt>
              <dd className="font-semibold text-rose-700">{counts?.open_conflicts ?? 0}</dd>
            </div>
          </dl>
        </div>
      </div>
    </div>
  );
}
