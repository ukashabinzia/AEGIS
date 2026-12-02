import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { AlertTriangle, ArrowLeft, Lock, ShieldAlert, UserPlus } from "lucide-react";
import { aegisApi } from "../api/aegisApi";
import type { UserRole } from "../api/types";

interface AuthLoginPageProps {
  role: UserRole;
}

export function AuthLoginPage({ role }: AuthLoginPageProps) {
  const navigate = useNavigate();
  const isAdmin = role === "ADMIN";

  const [mode, setMode] = useState<"login" | "register">("login");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    // Prime CSRF cookie and redirect if already authenticated in the matching role
    aegisApi
      .getAuthMe()
      .then((res) => {
        if (res.is_authenticated && res.role === role) {
          navigate(isAdmin ? "/admin" : "/citizen", { replace: true });
        }
      })
      .catch(() => {});
  }, [isAdmin, navigate, role]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      if (mode === "register" && !isAdmin) {
        await aegisApi.registerCitizen({
          username: username.trim(),
          password,
          full_name: fullName.trim(),
          email: email.trim(),
        });
      } else {
        await aegisApi.login({
          username: username.trim(),
          password,
          expected_role: role,
        });
      }
      navigate(isAdmin ? "/admin" : "/citizen", { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center px-4 py-10 text-slate-100">
      <div className="glass-panel w-full max-w-md rounded-2xl p-7">
        <Link
          to="/"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-400 hover:text-white"
        >
          <ArrowLeft className="h-3.5 w-3.5" /> Back to AEGIS
        </Link>

        <div className="mt-5 flex items-center gap-3">
          <div
            className={`flex h-10 w-10 items-center justify-center rounded-xl border ${
              isAdmin
                ? "border-sky-500/40 bg-sky-500/15 text-sky-300"
                : "border-red-500/40 bg-red-500/15 text-red-400"
            }`}
          >
            {isAdmin ? <Lock className="h-5 w-5" /> : <ShieldAlert className="h-5 w-5" />}
          </div>
          <div>
            <h1 className="text-xl font-bold text-white">
              {isAdmin
                ? "Command Centre Sign In"
                : mode === "register"
                ? "Create Citizen Account"
                : "Citizen Portal Sign In"}
            </h1>
            <p className="text-xs text-slate-400">
              {isAdmin
                ? "Authorized emergency dispatchers & commanders only"
                : "View your private incident status and safety alerts"}
            </p>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="mt-6 space-y-4">
          {mode === "register" && !isAdmin && (
            <>
              <div>
                <label className="block text-xs font-semibold text-slate-300">Full Name</label>
                <input
                  type="text"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="Your full name"
                  className="mt-1 w-full rounded-xl border border-slate-700 bg-navy-950/90 px-3.5 py-2.5 text-sm text-white"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-300">
                  Email (Optional)
                </label>
                <input
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="name@example.com"
                  className="mt-1 w-full rounded-xl border border-slate-700 bg-navy-950/90 px-3.5 py-2.5 text-sm text-white"
                />
              </div>
            </>
          )}

          <div>
            <label className="block text-xs font-semibold text-slate-300">Username</label>
            <input
              type="text"
              required
              autoComplete="username"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder={isAdmin ? "Dispatcher username" : "Citizen username"}
              className="mt-1 w-full rounded-xl border border-slate-700 bg-navy-950/90 px-3.5 py-2.5 text-sm text-white"
            />
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-300">Password</label>
            <input
              type="password"
              required
              autoComplete={mode === "register" ? "new-password" : "current-password"}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••"
              className="mt-1 w-full rounded-xl border border-slate-700 bg-navy-950/90 px-3.5 py-2.5 text-sm text-white"
            />
          </div>

          {error && (
            <div className="rounded-xl border border-red-500/40 bg-red-500/10 px-3.5 py-2.5 text-xs text-red-200">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={submitting}
            className={`w-full rounded-xl py-3 text-sm font-bold transition disabled:opacity-50 ${
              isAdmin
                ? "bg-slate-100 text-navy-950 hover:bg-white"
                : "bg-red-600 text-white hover:bg-red-500"
            }`}
          >
            {submitting
              ? "Authenticating..."
              : mode === "register"
              ? "Create Citizen Account"
              : "Sign In"}
          </button>
        </form>

        {!isAdmin && (
          <div className="mt-5 space-y-3 border-t border-slate-800 pt-4">
            <button
              type="button"
              onClick={() => {
                setError(null);
                setMode(mode === "login" ? "register" : "login");
              }}
              className="flex w-full items-center justify-center gap-1.5 rounded-xl border border-slate-700 py-2.5 text-xs font-semibold text-slate-300 hover:border-slate-500 hover:text-white"
            >
              <UserPlus className="h-3.5 w-3.5" />
              {mode === "login"
                ? "Need a citizen account? Register"
                : "Already registered? Sign in"}
            </button>

            <Link
              to="/citizen?sos=emergency"
              className="flex w-full items-center justify-center gap-2 rounded-xl border border-red-500/40 bg-red-500/10 py-2.5 text-xs font-bold text-red-300 hover:bg-red-500/20"
            >
              <AlertTriangle className="h-3.5 w-3.5" />
              Emergency SOS Without Sign-In
            </Link>
          </div>
        )}
      </div>
    </div>
  );
}
