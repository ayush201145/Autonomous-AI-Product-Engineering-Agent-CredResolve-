import { useState, type FormEvent } from "react";
import { ShieldCheck } from "lucide-react";
import { useAuth } from "../context/AuthContext";

const DEMO_ACCOUNTS = [
  { label: "Ops Analyst", email: "ops@credresolve.local", pass: "OpsDemo@2026" },
  { label: "Product Manager", email: "pm@credresolve.local", pass: "PmDemo@2026" },
  { label: "Senior Engineer", email: "eng@credresolve.local", pass: "EngDemo@2026" },
  { label: "Platform Admin", email: "admin@credresolve.local", pass: "AdminDemo@2026" },
];

export function LoginPage() {
  const { login, register } = useAuth();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("ops@credresolve.local");
  const [password, setPassword] = useState("OpsDemo@2026");
  const [fullName, setFullName] = useState("");
  const [roleName, setRoleName] = useState("ops_analyst");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      if (mode === "login") {
        await login(email, password);
      } else {
        await register(email, fullName, password, roleName);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-100 flex items-center justify-center p-4">
      <div className="w-full max-w-md bg-white border border-slate-200 rounded-lg shadow-sm p-6 space-y-5">
        <div className="flex items-center gap-2.5">
          <div className="p-2 rounded bg-slate-900 text-indigo-400">
            <ShieldCheck className="w-5 h-5" />
          </div>
          <div>
            <h1 className="text-lg font-semibold text-slate-900">ResolveOps</h1>
            <p className="text-xs text-slate-500">Autonomous AI Product &amp; Engineering Platform</p>
          </div>
        </div>

        <div className="flex border-b border-slate-200 text-sm">
          <button
            type="button"
            onClick={() => setMode("login")}
            className={`pb-2 px-3 font-medium border-b-2 ${
              mode === "login" ? "border-indigo-600 text-indigo-600" : "border-transparent text-slate-500"
            }`}
          >
            Sign In
          </button>
          <button
            type="button"
            onClick={() => setMode("register")}
            className={`pb-2 px-3 font-medium border-b-2 ${
              mode === "register" ? "border-indigo-600 text-indigo-600" : "border-transparent text-slate-500"
            }`}
          >
            Register
          </button>
        </div>

        {error && (
          <div className="p-2.5 rounded bg-rose-50 border border-rose-200 text-xs text-rose-700">{error}</div>
        )}

        <form onSubmit={handleSubmit} className="space-y-3.5">
          {mode === "register" && (
            <>
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">Full Name</label>
                <input
                  required
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  className="w-full px-3 py-2 text-sm border border-slate-300 rounded focus:outline-none focus:border-indigo-500"
                  placeholder="Aarav Mehta"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">Role</label>
                <select
                  value={roleName}
                  onChange={(e) => setRoleName(e.target.value)}
                  className="w-full px-3 py-2 text-sm border border-slate-300 rounded bg-white"
                >
                  <option value="ops_analyst">Ops Analyst</option>
                  <option value="product_manager">Product Manager</option>
                  <option value="engineer">Engineer</option>
                </select>
              </div>
            </>
          )}

          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Email</label>
            <input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full px-3 py-2 text-sm border border-slate-300 rounded focus:outline-none focus:border-indigo-500"
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Password</label>
            <input
              type="password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full px-3 py-2 text-sm border border-slate-300 rounded focus:outline-none focus:border-indigo-500"
            />
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="w-full py-2 px-4 rounded bg-indigo-600 hover:bg-indigo-700 text-white text-sm font-medium disabled:opacity-50"
          >
            {submitting ? "Please wait..." : mode === "login" ? "Sign In" : "Create Account"}
          </button>
        </form>

        {mode === "login" && (
          <div className="pt-3 border-t border-slate-200">
            <div className="text-[11px] font-medium text-slate-500 uppercase tracking-wide mb-2">
              Quick-fill seeded RBAC role (Dev Demo)
            </div>
            <div className="grid grid-cols-2 gap-2">
              {DEMO_ACCOUNTS.map((acct) => (
                <button
                  key={acct.email}
                  type="button"
                  onClick={() => {
                    setEmail(acct.email);
                    setPassword(acct.pass);
                  }}
                  className="text-left px-2.5 py-1.5 rounded border border-slate-200 hover:border-indigo-300 hover:bg-indigo-50/40 text-xs"
                >
                  <div className="font-medium text-slate-800">{acct.label}</div>
                  <div className="text-[10px] text-slate-500 truncate">{acct.email}</div>
                </button>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
