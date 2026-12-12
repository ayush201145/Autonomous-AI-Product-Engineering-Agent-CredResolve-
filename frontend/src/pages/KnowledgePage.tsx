import { useEffect, useState, type FormEvent } from "react";
import { AlertTriangle, Search, ThumbsDown, ThumbsUp } from "lucide-react";
import { StatusBadge } from "../components/StatusBadge";
import { useAuth } from "../context/AuthContext";
import { apiRequest } from "../lib/api";
import type { KnowledgeDoc } from "../types/api";

export function KnowledgePage() {
  const { hasPermission } = useAuth();
  const [docs, setDocs] = useState<KnowledgeDoc[]>([]);
  const [query, setQuery] = useState("");
  const [docType, setDocType] = useState("");
  const [includeOutdated, setIncludeOutdated] = useState(true);
  const [newTitle, setNewTitle] = useState("");
  const [newContent, setNewContent] = useState("");
  const [newType, setNewType] = useState("business_rule");
  const [error, setError] = useState<string | null>(null);

  const loadDocs = async () => {
    const params = new URLSearchParams();
    if (query.trim()) params.set("q", query.trim());
    if (docType) params.set("doc_type", docType);
    params.set("include_outdated", String(includeOutdated));
    const res = await apiRequest<{ items: KnowledgeDoc[] }>(`/knowledge?${params.toString()}`);
    setDocs(res.items);
  };

  useEffect(() => {
    loadDocs().catch((e) => setError(e.message));
  }, [docType, includeOutdated]);

  const handleSearch = (e: FormEvent) => {
    e.preventDefault();
    loadDocs().catch((err) => setError(err.message));
  };

  const handleAddDoc = async (e: FormEvent) => {
    e.preventDefault();
    if (!newTitle.trim() || !newContent.trim()) return;
    setError(null);
    try {
      await apiRequest("/knowledge", {
        method: "POST",
        body: JSON.stringify({
          doc_type: newType,
          title: newTitle.trim(),
          content: newContent.trim(),
          source_ref: "manual:kb_entry",
          status: "verified",
          tags: newTitle.toLowerCase().split(/\s+/).slice(0, 5),
        }),
      });
      setNewTitle("");
      setNewContent("");
      await loadDocs();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add document");
    }
  };

  const sendFeedback = async (docId: number, rating: "helpful" | "incorrect" | "outdated") => {
    setError(null);
    try {
      await apiRequest("/knowledge/feedback", {
        method: "POST",
        body: JSON.stringify({
          knowledge_doc_id: docId,
          rating,
          correction_text: `Marked ${rating} from Knowledge Base UI`,
        }),
      });
      await loadDocs();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Feedback submission failed");
    }
  };

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">Knowledge Base &amp; Continuous Learning</h1>
        <p className="text-sm text-slate-500">
          Hybrid retrieval across historical bugs, PRDs, business rules, and human feedback with outdated-source warnings.
        </p>
      </div>

      {error && (
        <div className="p-2.5 rounded bg-rose-50 border border-rose-200 text-xs text-rose-700">{error}</div>
      )}

      <form onSubmit={handleSearch} className="bg-white border border-slate-200 rounded-lg p-3 flex flex-wrap gap-3 items-center">
        <div className="flex-1 min-w-[220px] flex items-center gap-2 border border-slate-300 rounded px-3 py-1.5">
          <Search className="w-4 h-4 text-slate-400" />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search historical bugs, compliance policies, PRDs..."
            className="w-full text-sm focus:outline-none"
          />
        </div>
        <select
          value={docType}
          onChange={(e) => setDocType(e.target.value)}
          className="px-3 py-1.5 text-xs border border-slate-300 rounded bg-white"
        >
          <option value="">All Types</option>
          <option value="business_rule">Business Rule</option>
          <option value="resolved_bug">Resolved Bug</option>
          <option value="historical_prd">Historical PRD</option>
          <option value="product_doc">Product Doc</option>
        </select>
        <label className="inline-flex items-center gap-1.5 text-xs text-slate-600">
          <input
            type="checkbox"
            checked={includeOutdated}
            onChange={(e) => setIncludeOutdated(e.target.checked)}
          />
          Include outdated docs
        </label>
        <button
          type="submit"
          className="px-4 py-1.5 rounded bg-indigo-600 text-white text-xs font-medium hover:bg-indigo-700"
        >
          Search
        </button>
      </form>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="lg:col-span-2 space-y-3">
          {docs.map((d) => (
            <div key={d.id} className="bg-white border border-slate-200 rounded-lg p-4 space-y-2 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="font-semibold text-sm text-slate-900">{d.title}</div>
                <div className="flex items-center gap-1.5">
                  <StatusBadge value={d.doc_type} />
                  <StatusBadge value={d.status} />
                </div>
              </div>
              {d.warning && (
                <div className="p-2 rounded bg-yellow-50 border border-yellow-200 text-yellow-900 flex items-center gap-1.5">
                  <AlertTriangle className="w-3.5 h-3.5 shrink-0" /> {d.warning}
                </div>
              )}
              <p className="text-slate-700 leading-relaxed">{d.content}</p>
              <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-100 text-[11px] text-slate-500">
                <span>
                  Source: <code className="text-slate-700">{d.source_ref}</code> · Score: {d.feedback_score}
                </span>
                <div className="flex items-center gap-2">
                  <button
                    onClick={() => sendFeedback(d.id, "helpful")}
                    className="inline-flex items-center gap-1 px-2 py-1 rounded border border-slate-200 hover:bg-emerald-50 text-emerald-700"
                  >
                    <ThumbsUp className="w-3 h-3" /> Helpful
                  </button>
                  <button
                    onClick={() => sendFeedback(d.id, "outdated")}
                    className="inline-flex items-center gap-1 px-2 py-1 rounded border border-slate-200 hover:bg-amber-50 text-amber-800"
                  >
                    Mark Outdated
                  </button>
                  <button
                    onClick={() => sendFeedback(d.id, "incorrect")}
                    className="inline-flex items-center gap-1 px-2 py-1 rounded border border-slate-200 hover:bg-rose-50 text-rose-700"
                  >
                    <ThumbsDown className="w-3 h-3" /> Incorrect
                  </button>
                </div>
              </div>
            </div>
          ))}
        </div>

        {/* Add Knowledge Doc */}
        <div className="bg-white border border-slate-200 rounded-lg p-4 h-fit space-y-3 text-xs">
          <h2 className="text-sm font-semibold text-slate-900">Add Knowledge Document</h2>
          {!hasPermission("knowledge:write") ? (
            <div className="text-slate-500">
              Current role cannot author knowledge documents (requires Engineer, PM, or Admin).
            </div>
          ) : (
            <form onSubmit={handleAddDoc} className="space-y-2.5">
              <select
                value={newType}
                onChange={(e) => setNewType(e.target.value)}
                className="w-full px-2.5 py-1.5 border border-slate-300 rounded bg-white"
              >
                <option value="business_rule">Business Rule</option>
                <option value="product_doc">Product Doc</option>
                <option value="resolved_bug">Resolved Bug</option>
                <option value="historical_prd">Historical PRD</option>
              </select>
              <input
                value={newTitle}
                onChange={(e) => setNewTitle(e.target.value)}
                placeholder="Document title..."
                className="w-full px-2.5 py-1.5 border border-slate-300 rounded"
              />
              <textarea
                rows={4}
                value={newContent}
                onChange={(e) => setNewContent(e.target.value)}
                placeholder="Rule details, resolved RCA, or product architecture notes..."
                className="w-full px-2.5 py-1.5 border border-slate-300 rounded"
              />
              <button
                type="submit"
                className="w-full py-1.5 px-3 rounded bg-slate-900 text-white font-medium hover:bg-slate-800"
              >
                Save Knowledge Document
              </button>
            </form>
          )}
        </div>
      </div>
    </div>
  );
}
