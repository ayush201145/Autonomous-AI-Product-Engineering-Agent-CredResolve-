import { useEffect, useState, type FormEvent } from "react";
import { Activity, Cpu, Play, Shield, Users } from "lucide-react";
import { StatusBadge } from "../components/StatusBadge";
import { useAuth } from "../context/AuthContext";
import { apiRequest } from "../lib/api";
import type { EvaluationResult } from "../types/api";

interface AdminUser {
  id: number;
  email: string;
  full_name: string;
  role: string;
  permissions: string[];
  is_active: boolean;
}

interface ProviderInfo {
  provider: string;
  model: string;
  credentials_configured: boolean;
  live_llm_ready: boolean;
  allow_local_fallback: boolean;
  base_url: string;
  temperature: number;
  max_tokens: number;
}

interface AuditItem {
  id: number;
  actor_role: string;
  action: string;
  entity_type: string;
  entity_id: string;
  details: Record<string, unknown>;
  created_at: string;
}

export function AdminPage() {
  const { user, hasPermission } = useAuth();
  const isAdmin = hasPermission("admin:users");

  const [tab, setTab] = useState<"users" | "provider" | "evals" | "audit">("evals");
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [providerInfo, setProviderInfo] = useState<ProviderInfo | null>(null);
  const [evalRes, setEvalRes] = useState<EvaluationResult | null>(null);
  const [audits, setAudits] = useState<AuditItem[]>([]);
  const [runningEval, setRunningEval] = useState(false);

  // Provider form
  const [provName, setProvName] = useState("gemini");
  const [provModel, setProvModel] = useState("gemini-3.5-flash");
  const [provBaseUrl, setProvBaseUrl] = useState("");
  const [provApiKey, setProvApiKey] = useState("");
  const [allowFallback, setAllowFallback] = useState(true);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadAdminData = async () => {
    if (!isAdmin) return;
    const [uRes, pRes, eRes, aRes] = await Promise.all([
      apiRequest<{ items: AdminUser[] }>("/admin/users"),
      apiRequest<ProviderInfo>("/admin/provider"),
      apiRequest<EvaluationResult>("/admin/evaluations/latest"),
      apiRequest<{ items: AuditItem[] }>("/admin/audit-logs"),
    ]);
    setUsers(uRes.items);
    setProviderInfo(pRes);
    setProvName(pRes.provider);
    setProvModel(pRes.model);
    setProvBaseUrl(pRes.base_url);
    setAllowFallback(pRes.allow_local_fallback);
    if (eRes.has_run) setEvalRes(eRes);
    setAudits(aRes.items);
  };

  useEffect(() => {
    loadAdminData().catch((e) => setError(e.message));
  }, [isAdmin]);

  if (!isAdmin) {
    return (
      <div className="bg-white border border-slate-200 rounded-lg p-6 text-sm text-slate-600 space-y-2">
        <div className="font-semibold text-slate-900">Administration Access Restricted (RBAC)</div>
        <p>
          Signed in as <span className="font-mono">{user?.email}</span> ({user?.role}). Platform Admin role is
          required to manage roles, AI provider keys, evaluation benchmarks, and full audit logs.
        </p>
      </div>
    );
  }

  const handleRoleChange = async (userId: number, roleName: string) => {
    setError(null);
    await apiRequest(`/admin/users/${userId}/role`, {
      method: "PATCH",
      body: JSON.stringify({ role_name: roleName }),
    });
    await loadAdminData();
  };

  const handleSaveProvider = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    const updated = await apiRequest<ProviderInfo>("/admin/provider", {
      method: "PUT",
      body: JSON.stringify({
        provider: provName,
        model: provModel,
        base_url: provBaseUrl || null,
        allow_local_fallback: allowFallback,
        api_key: provApiKey.trim() || null,
      }),
    });
    setProviderInfo(updated);
    setProvApiKey("");
    setNotice("AI provider configuration updated. Secret keys are never stored in browser or returned in API responses.");
  };

  const handleRunEvals = async () => {
    setRunningEval(true);
    setError(null);
    try {
      const res = await apiRequest<EvaluationResult>("/admin/evaluations/run", { method: "POST" });
      setEvalRes(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Evaluation failed");
    } finally {
      setRunningEval(false);
    }
  };

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">Platform Administration &amp; Evaluation</h1>
        <p className="text-sm text-slate-500">
          RBAC roles, LLM provider settings, automated 12-metric AI evaluation suite, and immutable audit logs.
        </p>
      </div>

      <div className="flex flex-wrap gap-2 border-b border-slate-200 pb-2 text-xs font-medium">
        {[
          { id: "evals", label: "AI Evaluation Suite", icon: Activity },
          { id: "provider", label: "AI Provider Config", icon: Cpu },
          { id: "users", label: "Users & RBAC", icon: Users },
          { id: "audit", label: "Audit Logs", icon: Shield },
        ].map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            onClick={() => setTab(id as typeof tab)}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded ${
              tab === id ? "bg-slate-900 text-white" : "text-slate-600 hover:bg-slate-200/60"
            }`}
          >
            <Icon className="w-3.5 h-3.5" /> {label}
          </button>
        ))}
      </div>

      {error && <div className="p-2.5 rounded bg-rose-50 border border-rose-200 text-xs text-rose-700">{error}</div>}
      {notice && <div className="p-2.5 rounded bg-emerald-50 border border-emerald-200 text-xs text-emerald-800">{notice}</div>}

      {tab === "evals" && (
        <div className="bg-white border border-slate-200 rounded-lg p-4 space-y-4 text-xs">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-sm font-semibold text-slate-900">Automated AI Quality Evaluation</h2>
              <p className="text-slate-500">
                Executes end-to-end cases in an isolated DB to measure accuracy, hallucination rate, escalation, and latency.
              </p>
            </div>
            <button
              onClick={handleRunEvals}
              disabled={runningEval}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded bg-indigo-600 text-white font-medium hover:bg-indigo-700 disabled:opacity-50"
            >
              <Play className="w-3.5 h-3.5" />
              {runningEval ? "Running Evals..." : "Run Evaluation Suite"}
            </button>
          </div>

          {evalRes?.metrics && (
            <>
              <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                {Object.entries(evalRes.metrics).map(([k, v]) => (
                  <div key={k} className="p-2.5 rounded border border-slate-200 bg-slate-50">
                    <div className="text-[11px] text-slate-500 font-mono">{k}</div>
                    <div className="text-base font-semibold text-slate-900 mt-0.5">{String(v)}</div>
                  </div>
                ))}
              </div>
              <table className="w-full text-left border-t border-slate-200">
                <thead>
                  <tr className="text-slate-500 border-b border-slate-200">
                    <th className="py-2">Case</th>
                    <th className="py-2">Expected Cat</th>
                    <th className="py-2">Actual Cat</th>
                    <th className="py-2">Status</th>
                    <th className="py-2">Grounded</th>
                    <th className="py-2">Result</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {evalRes.cases.map((c) => (
                    <tr key={c.case_id}>
                      <td className="py-2 font-medium">{c.title}</td>
                      <td className="py-2 font-mono">{c.expected_category}</td>
                      <td className="py-2 font-mono">{c.actual_category}</td>
                      <td className="py-2 font-mono">{c.actual_status}</td>
                      <td className="py-2">{c.grounded ? "Yes" : "No"}</td>
                      <td className="py-2">
                        <StatusBadge value={c.passed ? "resolved" : "rejected"} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          )}
        </div>
      )}

      {tab === "provider" && providerInfo && (
        <form onSubmit={handleSaveProvider} className="bg-white border border-slate-200 rounded-lg p-5 space-y-4 text-xs max-w-2xl">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-900">AI Provider Runtime Configuration</h2>
            <StatusBadge value={providerInfo.live_llm_ready ? "verified" : "pending"} />
          </div>
          <div className="p-2.5 rounded bg-slate-50 border border-slate-200 text-slate-600">
            Active status: provider=<code>{providerInfo.provider}</code>, live_llm_ready=
            <code>{String(providerInfo.live_llm_ready)}</code>, credentials_configured=
            <code>{String(providerInfo.credentials_configured)}</code>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div>
              <label className="block font-medium text-slate-700 mb-1">Provider</label>
              <select
                value={provName}
                onChange={(e) => {
                  const next = e.target.value;
                  setProvName(next);
                  if (next === "gemini") setProvModel("gemini-3.5-flash");
                  else if (next === "openai") setProvModel("gpt-4o-mini");
                  else if (next === "anthropic") setProvModel("claude-3-5-sonnet-latest");
                  else if (next === "ollama") setProvModel("llama3.1");
                  else setProvModel("deterministic-agent-v1");
                }}
                className="w-full px-3 py-2 border border-slate-300 rounded bg-white"
              >
                <option value="gemini">gemini (Google Gemini 3.5 Flash)</option>
                <option value="openai">openai (OpenAI / Compatible)</option>
                <option value="anthropic">anthropic (Claude)</option>
                <option value="ollama">ollama (Local Server)</option>
                <option value="local_adapter">local_adapter (Deterministic Offline)</option>
              </select>
            </div>
            <div>
              <label className="block font-medium text-slate-700 mb-1">Model Name</label>
              <input
                value={provModel}
                onChange={(e) => setProvModel(e.target.value)}
                className="w-full px-3 py-2 border border-slate-300 rounded"
              />
            </div>
          </div>
          <div>
            <label className="block font-medium text-slate-700 mb-1">Runtime API Key (optional, stored in server memory only)</label>
            <input
              type="password"
              value={provApiKey}
              onChange={(e) => setProvApiKey(e.target.value)}
              placeholder="Leave blank to keep .env key or local adapter"
              className="w-full px-3 py-2 border border-slate-300 rounded"
            />
          </div>
          <label className="inline-flex items-center gap-2 text-slate-700">
            <input
              type="checkbox"
              checked={allowFallback}
              onChange={(e) => setAllowFallback(e.target.checked)}
            />
            Allow safe fallback to local deterministic adapter if cloud credentials fail
          </label>
          <div>
            <button type="submit" className="px-4 py-2 rounded bg-indigo-600 text-white font-medium hover:bg-indigo-700">
              Save Provider Settings
            </button>
          </div>
        </form>
      )}

      {tab === "users" && (
        <div className="bg-white border border-slate-200 rounded-lg p-4 text-xs overflow-x-auto">
          <table className="w-full text-left">
            <thead className="border-b border-slate-200 text-slate-500">
              <tr>
                <th className="py-2 pr-3">User</th>
                <th className="py-2 pr-3">Email</th>
                <th className="py-2 pr-3">Role</th>
                <th className="py-2">Permissions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {users.map((u) => (
                <tr key={u.id}>
                  <td className="py-2.5 pr-3 font-medium text-slate-900">{u.full_name}</td>
                  <td className="py-2.5 pr-3 font-mono text-slate-600">{u.email}</td>
                  <td className="py-2.5 pr-3">
                    <select
                      value={u.role}
                      onChange={(e) => handleRoleChange(u.id, e.target.value)}
                      className="px-2 py-1 border border-slate-300 rounded bg-white"
                    >
                      <option value="ops_analyst">ops_analyst</option>
                      <option value="product_manager">product_manager</option>
                      <option value="engineer">engineer</option>
                      <option value="admin">admin</option>
                    </select>
                  </td>
                  <td className="py-2.5 font-mono text-[11px] text-slate-500">{u.permissions.join(", ")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {tab === "audit" && (
        <div className="bg-white border border-slate-200 rounded-lg p-4 text-xs overflow-x-auto">
          <table className="w-full text-left">
            <thead className="border-b border-slate-200 text-slate-500">
              <tr>
                <th className="py-2 pr-3">ID</th>
                <th className="py-2 pr-3">Action</th>
                <th className="py-2 pr-3">Role</th>
                <th className="py-2 pr-3">Entity</th>
                <th className="py-2">Details</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {audits.map((a) => (
                <tr key={a.id}>
                  <td className="py-2 pr-3 font-mono">#{a.id}</td>
                  <td className="py-2 pr-3 font-mono font-medium text-slate-900">{a.action}</td>
                  <td className="py-2 pr-3">{a.actor_role}</td>
                  <td className="py-2 pr-3 font-mono">
                    {a.entity_type}:{a.entity_id}
                  </td>
                  <td className="py-2 font-mono text-[11px] text-slate-600">{JSON.stringify(a.details)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
