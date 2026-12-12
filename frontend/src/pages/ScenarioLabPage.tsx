import { useEffect, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { FlaskConical, Play, Sparkles } from "lucide-react";
import { apiRequest } from "../lib/api";
import type { ScenarioItem } from "../types/api";

export function ScenarioLabPage() {
  const navigate = useNavigate();
  const [scenarios, setScenarios] = useState<ScenarioItem[]>([]);
  const [runningId, setRunningId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Custom Unseen Evaluation Form
  const [customTitle, setCustomTitle] = useState("Unseen Live Evaluation Request");
  const [initialPrompt, setInitialPrompt] = useState("");
  const [followupPrompt, setFollowupPrompt] = useState("");
  const [contradictoryPrompt, setContradictoryPrompt] = useState("");
  const [stakeholderName, setStakeholderName] = useState("Compliance Officer");
  const [injectFailure, setInjectFailure] = useState(false);

  useEffect(() => {
    apiRequest<{ scenarios: ScenarioItem[] }>("/scenarios")
      .then((res) => setScenarios(res.scenarios))
      .catch((e) => setError(e.message));
  }, []);

  const runScenario = async (id: string, mode: "first_turn" | "full") => {
    setRunningId(id);
    setError(null);
    try {
      const res = await apiRequest<{ conversation_id: number }>(`/scenarios/${id}/run`, {
        method: "POST",
        body: JSON.stringify({ mode }),
      });
      navigate(`/workspace/${res.conversation_id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to run scenario");
    } finally {
      setRunningId(null);
    }
  };

  const handleCustomEval = async (e: FormEvent) => {
    e.preventDefault();
    if (!initialPrompt.trim()) return;
    setRunningId("custom");
    setError(null);
    try {
      const res = await apiRequest<{ conversation_id: number }>("/scenarios/custom-eval", {
        method: "POST",
        body: JSON.stringify({
          title: customTitle.trim(),
          initial_prompt: initialPrompt.trim(),
          followup_prompt: followupPrompt.trim() || null,
          contradictory_prompt: contradictoryPrompt.trim() || null,
          stakeholder_name: stakeholderName.trim() || null,
          failure_injection_mode: injectFailure ? "test_failure" : null,
        }),
      });
      navigate(`/workspace/${res.conversation_id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to run custom evaluation");
    } finally {
      setRunningId(null);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">Mandatory Scenario &amp; Live Evaluation Lab</h1>
        <p className="text-sm text-slate-500">
          Execute any of the 5 assignment scenarios end-to-end through the real agent pipeline, or test previously
          unseen requests, contradictions, and injected sandbox failures.
        </p>
      </div>

      {error && (
        <div className="p-2.5 rounded bg-rose-50 border border-rose-200 text-xs text-rose-700">{error}</div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {scenarios.map((s) => (
          <div key={s.id} className="bg-white border border-slate-200 rounded-lg p-4 flex flex-col justify-between gap-3">
            <div className="space-y-2">
              <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                <FlaskConical className="w-4 h-4 text-indigo-600" />
                {s.title}
              </div>
              <p className="text-xs text-slate-600">{s.description}</p>
              <div className="p-2 rounded bg-slate-50 border border-slate-200 text-[11px] font-mono text-slate-700 space-y-1">
                {s.turns.map((t, idx) => (
                  <div key={idx}>
                    Turn {idx + 1}
                    {t.stakeholder_name ? ` (${t.stakeholder_name})` : ""}: "{t.content}"
                  </div>
                ))}
              </div>
            </div>
            <div className="flex flex-wrap gap-2 pt-1">
              <button
                onClick={() => runScenario(s.id, "full")}
                disabled={runningId !== null}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-indigo-600 text-white text-xs font-medium hover:bg-indigo-700 disabled:opacity-50"
              >
                <Play className="w-3.5 h-3.5" />
                {runningId === s.id ? "Running..." : "Run Full Scenario"}
              </button>
              {s.turns.length > 1 && (
                <button
                  onClick={() => runScenario(s.id, "first_turn")}
                  disabled={runningId !== null}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded border border-slate-300 text-slate-700 text-xs font-medium hover:bg-slate-50 disabled:opacity-50"
                >
                  Start Turn 1 Interactively
                </button>
              )}
            </div>
          </div>
        ))}
      </div>

      {/* Custom Live Evaluation & Failure Injection */}
      <form
        onSubmit={handleCustomEval}
        className="bg-white border border-slate-200 rounded-lg p-5 space-y-3 text-xs"
      >
        <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
          <Sparkles className="w-4 h-4 text-indigo-600" />
          Live Evaluation: Submit Unseen Problem / Contradiction / Failure Injection
        </div>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <div>
            <label className="block font-medium text-slate-700 mb-1">Title</label>
            <input
              value={customTitle}
              onChange={(e) => setCustomTitle(e.target.value)}
              className="w-full px-3 py-2 border border-slate-300 rounded"
            />
          </div>
          <div>
            <label className="block font-medium text-slate-700 mb-1">Optional Stakeholder Name</label>
            <input
              value={stakeholderName}
              onChange={(e) => setStakeholderName(e.target.value)}
              className="w-full px-3 py-2 border border-slate-300 rounded"
            />
          </div>
        </div>
        <div>
          <label className="block font-medium text-slate-700 mb-1">Initial Natural-Language Request *</label>
          <input
            required
            value={initialPrompt}
            onChange={(e) => setInitialPrompt(e.target.value)}
            placeholder='e.g. "The dialer is very slow during evening batches." or "We need an option to download daily CSV reports."'
            className="w-full px-3 py-2 border border-slate-300 rounded"
          />
        </div>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <div>
            <label className="block font-medium text-slate-700 mb-1">Optional Follow-up Turn</label>
            <input
              value={followupPrompt}
              onChange={(e) => setFollowupPrompt(e.target.value)}
              placeholder="Provide additional context or leave blank to answer interactively..."
              className="w-full px-3 py-2 border border-slate-300 rounded"
            />
          </div>
          <div>
            <label className="block font-medium text-slate-700 mb-1">Optional Contradictory Stakeholder Input</label>
            <input
              value={contradictoryPrompt}
              onChange={(e) => setContradictoryPrompt(e.target.value)}
              placeholder="Optional conflicting requirement to test preservation..."
              className="w-full px-3 py-2 border border-slate-300 rounded"
            />
          </div>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
          <label className="inline-flex items-center gap-2 text-slate-700 font-medium">
            <input
              type="checkbox"
              checked={injectFailure}
              onChange={(e) => setInjectFailure(e.target.checked)}
            />
            Deliberately inject sandbox test failure (tests recovery &amp; escalation)
          </label>
          <button
            type="submit"
            disabled={runningId !== null}
            className="px-4 py-2 rounded bg-slate-900 text-white font-medium hover:bg-slate-800 disabled:opacity-50"
          >
            {runningId === "custom" ? "Executing..." : "Run Live Evaluation"}
          </button>
        </div>
      </form>
    </div>
  );
}
