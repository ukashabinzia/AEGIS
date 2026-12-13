import { useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { Lock, LogOut, ShieldAlert } from "lucide-react";
import { aegisApi } from "../api/aegisApi";
import type { AuthUserProfile, UserRole } from "../api/types";

interface AuthLoginPageProps {
  role: UserRole;
}

interface LoginRouteState {
  accessDenied?: string;
}

export function AuthLoginPage({ role }: AuthLoginPageProps) {
  const navigate = useNavigate();
  const location = useLocation();
  const routeState = (location.state as LoginRouteState | null) || null;
  const isAdmin = role === "ADMIN";

  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [checkingExisting, setCheckingExisting] = useState(true);
  const [mismatchedUser, setMismatchedUser] = useState<AuthUserProfile | null>(null);
  const [error, setError] = useState<string | null>(routeState?.accessDenied || null);

  useEffect(() => {
    let mounted = true;
    // Prime CSRF cookie and verify any existing browser session
    aegisApi
      .getAuthMe()
      .then((res) => {
        if (!mounted) return;
        if (res.is_authenticated && res.role === role) {
          navigate(isAdmin ? "/admin" : "/admin/login", { replace: true });
          return;
        }
        if (res.is_authenticated && res.user && res.role !== role) {
          setMismatchedUser(res.user);
          setError(
            `Signed in as "${res.user.username}" (${res.role}), which does not have administrator privileges. Sign in with an administrator account or sign out first.`
          );
        }
      })
      .catch(() => {
        // Backend unreachable or cold-starting; allow user to submit login form
      })
      .finally(() => {
        if (mounted) setCheckingExisting(false);
      });
    return () => {
      mounted = false;
    };
  }, [isAdmin, navigate, role]);

  async function handleSignOutExisting() {
    setError(null);
    setSubmitting(true);
    try {
      await aegisApi.logout();
      setMismatchedUser(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to sign out existing session.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      // 1. Submit credentials with strict portal expected_role enforcement
      const loginRes = await aegisApi.login({
        username: username.trim(),
        password,
        expected_role: role,
      });

      if (!loginRes.is_authenticated || loginRes.role !== role) {
        setError("Access denied: this account does not have administrator privileges.");
        return;
      }

      // 2. Verify that the browser persisted & transmitted the HttpOnly session cookie
      const verified = await aegisApi.getAuthMe();
      if (!verified.is_authenticated || !verified.user) {
        setError(
          "Sign-in succeeded, but your mobile browser blocked the secure session cookie. Please allow cookies for this site or disable strict cross-site tracking, then try again."
        );
        return;
      }

      if (verified.role !== role) {
        setMismatchedUser(verified.user);
        setError(
          "Access denied: administrator privileges are required to open the Command Centre."
        );
        return;
      }

      // 3. Only navigate after session verification succeeds
      setMismatchedUser(null);
      navigate("/admin", { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center px-4 py-8 text-slate-100">
      <div className="glass-panel w-full max-w-md rounded-2xl p-5 sm:p-7">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-sky-500/40 bg-sky-500/15 text-sky-300">
            {isAdmin ? <Lock className="h-5 w-5" /> : <ShieldAlert className="h-5 w-5" />}
          </div>
          <div className="min-w-0">
            <h1 className="text-lg font-bold text-white sm:text-xl">
              AEGIS Command Centre
            </h1>
            <p className="text-xs text-slate-400">
              Authorized emergency dispatchers &amp; commanders only
            </p>
          </div>
        </div>

        {checkingExisting && (
          <p className="mt-4 text-xs text-slate-400">Checking existing session...</p>
        )}

        {mismatchedUser && (
          <div className="mt-4 rounded-xl border border-amber-500/40 bg-amber-500/10 p-3 text-xs text-amber-200">
            <p>
              Active non-admin session detected: <strong>@{mismatchedUser.username}</strong> (
              {mismatchedUser.role}).
            </p>
            <button
              type="button"
              onClick={handleSignOutExisting}
              disabled={submitting}
              className="mt-2 inline-flex items-center gap-1.5 rounded-lg border border-amber-400/50 bg-amber-500/20 px-3 py-1.5 font-semibold text-amber-100 hover:bg-amber-500/30 disabled:opacity-50"
            >
              <LogOut className="h-3.5 w-3.5" /> Sign Out Current Account
            </button>
          </div>
        )}

        <form onSubmit={handleSubmit} className="mt-6 space-y-4">
          <div>
            <label htmlFor="aegis-username" className="block text-xs font-semibold text-slate-300">
              Username
            </label>
            <input
              id="aegis-username"
              type="text"
              required
              autoComplete="username"
              autoCapitalize="none"
              autoCorrect="off"
              spellCheck={false}
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="Dispatcher username"
              className="mt-1 w-full rounded-xl border border-slate-700 bg-navy-950/90 px-3.5 py-2.5 text-base text-white sm:text-sm"
            />
          </div>

          <div>
            <label htmlFor="aegis-password" className="block text-xs font-semibold text-slate-300">
              Password
            </label>
            <input
              id="aegis-password"
              type="password"
              required
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••"
              className="mt-1 w-full rounded-xl border border-slate-700 bg-navy-950/90 px-3.5 py-2.5 text-base text-white sm:text-sm"
            />
          </div>

          {error && (
            <div
              role="alert"
              className="rounded-xl border border-red-500/40 bg-red-500/10 px-3.5 py-2.5 text-xs leading-relaxed text-red-200"
            >
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={submitting}
            className="w-full rounded-xl bg-slate-100 py-3 text-sm font-bold text-navy-950 transition hover:bg-white disabled:opacity-50"
          >
            {submitting ? "Verifying session..." : "Sign In to Command Centre"}
          </button>
        </form>
      </div>
    </div>
  );
}
