const COLOR_MAP: Record<string, string> = {
  bug: "bg-red-50 text-red-700 border-red-200",
  new_feature: "bg-indigo-50 text-indigo-700 border-indigo-200",
  enhancement: "bg-sky-50 text-sky-700 border-sky-200",
  config_or_ops: "bg-amber-50 text-amber-800 border-amber-200",
  duplicate: "bg-slate-100 text-slate-700 border-slate-300",

  resolved: "bg-emerald-50 text-emerald-700 border-emerald-200",
  approved: "bg-emerald-50 text-emerald-700 border-emerald-200",
  verified: "bg-emerald-50 text-emerald-700 border-emerald-200",
  validating: "bg-teal-50 text-teal-700 border-teal-200",
  awaiting_approval: "bg-amber-50 text-amber-800 border-amber-200",
  pending: "bg-amber-50 text-amber-800 border-amber-200",
  pending_approval: "bg-amber-50 text-amber-800 border-amber-200",
  escalated: "bg-rose-50 text-rose-700 border-rose-200",
  conflict_detected: "bg-rose-50 text-rose-700 border-rose-200",
  reopened: "bg-orange-50 text-orange-800 border-orange-200",
  rejected: "bg-red-50 text-red-700 border-red-200",
  outdated: "bg-yellow-50 text-yellow-800 border-yellow-200",
  conflicting: "bg-rose-50 text-rose-700 border-rose-200",
  compliance_restricted: "bg-amber-50 text-amber-800 border-amber-200",
  investigating: "bg-blue-50 text-blue-700 border-blue-200",
  in_progress: "bg-blue-50 text-blue-700 border-blue-200",
};

export function StatusBadge({ value }: { value: string | null | undefined }) {
  const key = (value || "unknown").toLowerCase();
  const cls = COLOR_MAP[key] || "bg-slate-100 text-slate-700 border-slate-200";
  return (
    <span className={`inline-flex items-center px-2 py-0.5 rounded text-xs font-medium border ${cls}`}>
      {value || "unknown"}
    </span>
  );
}
