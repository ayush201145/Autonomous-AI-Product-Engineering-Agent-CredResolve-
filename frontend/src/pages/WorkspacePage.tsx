import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { AlertTriangle, ExternalLink, Plus, Send } from "lucide-react";
import { StatusBadge } from "../components/StatusBadge";
import { apiRequest } from "../lib/api";
import type { ConversationDetail, ConversationSummary } from "../types/api";

export function WorkspacePage() {
  const { conversationId } = useParams();
  const navigate = useNavigate();

  const [list, setList] = useState<ConversationSummary[]>([]);
  const [detail, setDetail] = useState<ConversationDetail | null>(null);
  const [newTitle, setNewTitle] = useState("");
  const [messageInput, setMessageInput] = useState("");
  const [stakeholderName, setStakeholderName] = useState("");
  const [injectFailure, setInjectFailure] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadList = async () => {
    const res = await apiRequest<{ items: ConversationSummary[] }>("/conversations");
    setList(res.items);
    if (!conversationId && res.items.length > 0) {
      navigate(`/workspace/${res.items[0].id}`, { replace: true });
    }
  };

  const loadDetail = async (id: string) => {
    const res = await apiRequest<ConversationDetail>(`/conversations/${id}`);
    setDetail(res);
  };

  useEffect(() => {
    loadList().catch((e) => setError(e.message));
  }, []);

  useEffect(() => {
    if (conversationId) {
      loadDetail(conversationId).catch((e) => setError(e.message));
    }
  }, [conversationId]);

  const handleCreateConversation = async (e: FormEvent) => {
    e.preventDefault();
    if (!newTitle.trim()) return;
    setError(null);
    const res = await apiRequest<{ conversation: { id: number } }>("/conversations", {
      method: "POST",
      body: JSON.stringify({ title: newTitle.trim() }),
    });
    setNewTitle("");
    await loadList();
    navigate(`/workspace/${res.conversation.id}`);
  };

  const handleSendMessage = async (e: FormEvent) => {
    e.preventDefault();
    if (!conversationId || !messageInput.trim()) return;
    setSending(true);
    setError(null);
    try {
      await apiRequest(`/conversations/${conversationId}/messages`, {
        method: "POST",
        body: JSON.stringify({
          content: messageInput.trim(),
          stakeholder_name: stakeholderName.trim() || null,
          failure_injection_mode: injectFailure ? "test_failure" : null,
        }),
      });
      setMessageInput("");
      await loadDetail(conversationId);
      await loadList();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to process message");
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">AI Request Workspace</h1>
          <p className="text-sm text-slate-500">
            Multi-turn context gathering, dynamic classification, tool execution, and stakeholder inputs.
          </p>
        </div>
        <form onSubmit={handleCreateConversation} className="flex gap-2">
          <input
            value={newTitle}
            onChange={(e) => setNewTitle(e.target.value)}
            placeholder="New conversation title..."
            className="px-3 py-1.5 text-sm border border-slate-300 rounded bg-white"
          />
          <button
            type="submit"
            className="inline-flex items-center gap-1 px-3 py-1.5 rounded bg-indigo-600 text-white text-xs font-medium hover:bg-indigo-700"
          >
            <Plus className="w-3.5 h-3.5" /> New
          </button>
        </form>
      </div>

      {error && (
        <div className="p-2.5 rounded bg-rose-50 border border-rose-200 text-xs text-rose-700">{error}</div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Conversation List */}
        <div className="lg:col-span-3 bg-white border border-slate-200 rounded-lg p-3 max-h-[75vh] overflow-y-auto space-y-1.5">
          <div className="text-xs font-semibold text-slate-500 uppercase px-1 mb-2">Conversations</div>
          {list.length === 0 ? (
            <div className="text-xs text-slate-400 px-1 py-4">No conversations yet.</div>
          ) : (
            list.map((c) => (
              <Link
                key={c.id}
                to={`/workspace/${c.id}`}
                className={`block p-2.5 rounded border text-xs ${
                  String(c.id) === conversationId
                    ? "border-indigo-500 bg-indigo-50/60"
                    : "border-slate-200 hover:bg-slate-50"
                }`}
              >
                <div className="font-medium text-slate-900 truncate">{c.title}</div>
                <div className="flex items-center justify-between mt-1.5 gap-1">
                  <span className="text-[11px] text-slate-500 font-mono">{c.issue_key || `#${c.id}`}</span>
                  <StatusBadge value={c.issue_type || c.workflow_stage} />
                </div>
              </Link>
            ))
          )}
        </div>

        {/* Chat Stream */}
        <div className="lg:col-span-5 bg-white border border-slate-200 rounded-lg flex flex-col h-[75vh]">
          {!detail ? (
            <div className="p-6 text-sm text-slate-500 m-auto">
              Select or create a conversation to begin interacting with ResolveOps.
            </div>
          ) : (
            <>
              <div className="p-3 border-b border-slate-200 flex items-center justify-between gap-2">
                <div className="min-w-0">
                  <div className="text-sm font-semibold text-slate-900 truncate">{detail.conversation.title}</div>
                  <div className="text-[11px] text-slate-500">
                    Stage: <span className="font-mono">{detail.conversation.workflow_stage}</span> · Agent:{" "}
                    <span className="font-mono">{detail.conversation.active_agent}</span>
                  </div>
                </div>
                {detail.issue && <StatusBadge value={detail.issue.status} />}
              </div>

              <div className="flex-1 p-4 overflow-y-auto space-y-3">
                {detail.messages.map((m) => (
                  <div
                    key={m.id}
                    className={`p-3 rounded-lg border text-xs leading-relaxed whitespace-pre-wrap ${
                      m.sender_role === "assistant"
                        ? "bg-slate-50 border-slate-200 text-slate-800"
                        : m.sender_role === "stakeholder"
                          ? "bg-amber-50 border-amber-200 text-amber-950 ml-4"
                          : "bg-indigo-50 border-indigo-200 text-slate-900 ml-6"
                    }`}
                  >
                    <div className="flex items-center justify-between mb-1">
                      <span className="font-semibold text-[11px]">{m.author_name}</span>
                      <span className="text-[10px] uppercase text-slate-400">{m.sender_role}</span>
                    </div>
                    {m.content}
                    {Boolean(m.metadata?.used_fallback) && (
                      <div className="mt-2 text-[10px] text-amber-700 font-medium">
                        Provider note: Local deterministic adapter used (no live LLM API key active).
                      </div>
                    )}
                  </div>
                ))}
              </div>

              <form onSubmit={handleSendMessage} className="p-3 border-t border-slate-200 space-y-2 bg-slate-50">
                <div className="flex flex-wrap items-center gap-3 text-[11px]">
                  <input
                    value={stakeholderName}
                    onChange={(e) => setStakeholderName(e.target.value)}
                    placeholder="Optional: Stakeholder name (e.g. VP Sales)"
                    className="px-2 py-1 border border-slate-300 rounded bg-white text-xs flex-1 min-w-[180px]"
                  />
                  <label className="inline-flex items-center gap-1.5 text-slate-600 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={injectFailure}
                      onChange={(e) => setInjectFailure(e.target.checked)}
                    />
                    Inject test failure
                  </label>
                </div>
                <div className="flex gap-2">
                  <input
                    value={messageInput}
                    onChange={(e) => setMessageInput(e.target.value)}
                    placeholder="Describe problem, answer follow-up, or submit stakeholder requirement..."
                    className="flex-1 px-3 py-2 text-sm border border-slate-300 rounded bg-white focus:outline-none focus:border-indigo-500"
                  />
                  <button
                    type="submit"
                    disabled={sending}
                    className="inline-flex items-center gap-1 px-3.5 py-2 rounded bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-medium disabled:opacity-50"
                  >
                    <Send className="w-3.5 h-3.5" />
                    {sending ? "Running..." : "Send"}
                  </button>
                </div>
              </form>
            </>
          )}
        </div>

        {/* Live Context & Evidence Inspector */}
        <div className="lg:col-span-4 bg-white border border-slate-200 rounded-lg p-4 max-h-[75vh] overflow-y-auto space-y-4 text-xs">
          {!detail ? (
            <div className="text-slate-400">Context inspector will appear here.</div>
          ) : (
            <>
              {/* Quick Navigation Links */}
              {(detail.issue || detail.prd_id) && (
                <div className="flex flex-wrap gap-2">
                  {detail.issue && (
                    <Link
                      to={`/investigations/${detail.issue.id}`}
                      className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded bg-slate-900 text-white font-medium hover:bg-slate-800"
                    >
                      Inspect Issue {detail.issue.issue_key} <ExternalLink className="w-3 h-3" />
                    </Link>
                  )}
                  {detail.prd_id && (
                    <Link
                      to={`/prds/${detail.prd_id}`}
                      className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded bg-indigo-600 text-white font-medium hover:bg-indigo-700"
                    >
                      Open PRD #{detail.prd_id} <ExternalLink className="w-3 h-3" />
                    </Link>
                  )}
                </div>
              )}

              {/* Requirement State */}
              {detail.requirement_state && (
                <div className="space-y-2 border-t border-slate-100 pt-3">
                  <div className="flex items-center justify-between font-semibold text-slate-800">
                    <span>Requirement Gathering</span>
                    <span>{Math.round(detail.requirement_state.completeness_score * 100)}% complete</span>
                  </div>
                  <div className="w-full h-1.5 bg-slate-100 rounded overflow-hidden">
                    <div
                      className="h-full bg-indigo-600"
                      style={{ width: `${Math.round(detail.requirement_state.completeness_score * 100)}%` }}
                    />
                  </div>
                  {detail.requirement_state.assumptions_challenged.length > 0 && (
                    <div className="p-2 rounded bg-amber-50 border border-amber-200 text-amber-900 space-y-1">
                      <div className="font-semibold flex items-center gap-1">
                        <AlertTriangle className="w-3.5 h-3.5" /> Assumptions Challenged
                      </div>
                      {detail.requirement_state.assumptions_challenged.map((c, idx) => (
                        <div key={idx}>{c}</div>
                      ))}
                    </div>
                  )}
                  <div className="bg-slate-50 rounded p-2 font-mono text-[11px] space-y-0.5">
                    {Object.entries(detail.requirement_state.structured_slots).map(([k, v]) => (
                      <div key={k}>
                        <span className="text-slate-500">{k}:</span> {v}
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Classification History */}
              {detail.classifications.length > 0 && (
                <div className="space-y-2 border-t border-slate-100 pt-3">
                  <div className="font-semibold text-slate-800">Classification History</div>
                  {detail.classifications.map((cl) => (
                    <div
                      key={cl.id}
                      className={`p-2 rounded border ${cl.is_current ? "border-indigo-300 bg-indigo-50/40" : "border-slate-200 opacity-75"}`}
                    >
                      <div className="flex items-center justify-between">
                        <StatusBadge value={cl.category} />
                        <span className="text-[11px] text-slate-500">
                          {Math.round(cl.confidence * 100)}% {cl.is_current ? "(current)" : "(superseded)"}
                        </span>
                      </div>
                      <p className="mt-1 text-slate-700">{cl.rationale}</p>
                    </div>
                  ))}
                </div>
              )}

              {/* Evidence & Tool Execution Trace */}
              {detail.tool_executions.length > 0 && (
                <div className="space-y-1.5 border-t border-slate-100 pt-3">
                  <div className="font-semibold text-slate-800">Tool Executions ({detail.tool_executions.length})</div>
                  {detail.tool_executions.map((t) => (
                    <div key={t.id} className="p-2 rounded bg-slate-50 border border-slate-200">
                      <div className="flex justify-between font-mono text-[11px]">
                        <span className="font-semibold">{t.tool_name}</span>
                        <span className="text-slate-500">{t.duration_ms}ms</span>
                      </div>
                      <div className="text-slate-600 mt-0.5">{t.result_summary}</div>
                    </div>
                  ))}
                </div>
              )}

              {/* Suggested Next Actions */}
              {detail.issue && detail.issue.suggested_next_actions.length > 0 && (
                <div className="space-y-1 border-t border-slate-100 pt-3">
                  <div className="font-semibold text-slate-800">Suggested Next Actions</div>
                  <ul className="list-disc pl-4 space-y-1 text-slate-600">
                    {detail.issue.suggested_next_actions.map((a, i) => (
                      <li key={i}>{a}</li>
                    ))}
                  </ul>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
