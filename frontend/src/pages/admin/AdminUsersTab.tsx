import { useCallback, useEffect, useState } from "react";
import { KeyRound, Power, Shield, UserPlus } from "lucide-react";
import { aegisApi } from "../../api/aegisApi";
import type { AdminAccountItem, AdminAuditLogItem } from "../../api/types";

export function AdminUsersTab() {
  const [admins, setAdmins] = useState<AdminAccountItem[]>([]);
  const [auditLogs, setAuditLogs] = useState<AdminAuditLogItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [feedback, setFeedback] = useState<{ ok: boolean; text: string } | null>(null);

  const [username, setUsername] = useState("");
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [saving, setSaving] = useState(false);

  const [resetTargetId, setResetTargetId] = useState<number | null>(null);
  const [newPassword, setNewPassword] = useState("");

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const res = await aegisApi.listAdminUsers();
      setAdmins(res.results);
      setAuditLogs(res.audit_logs);
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "Superuser access required.",
      });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  async function handleCreateAdmin(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setFeedback(null);
    try {
      const created = await aegisApi.createAdminUser({
        username: username.trim(),
        full_name: fullName.trim(),
        email: email.trim(),
        password,
      });
      setUsername("");
      setFullName("");
      setEmail("");
      setPassword("");
      setFeedback({ ok: true, text: `Created administrator account "${created.username}".` });
      await loadData();
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "Failed to create administrator.",
      });
    } finally {
      setSaving(false);
    }
  }

  async function handleToggleActive(admin: AdminAccountItem) {
    setSaving(true);
    setFeedback(null);
    try {
      const updated = await aegisApi.toggleAdminUserActive(admin.id);
      setFeedback({
        ok: true,
        text: `Account "${updated.username}" is now ${updated.is_active ? "ACTIVE" : "DEACTIVATED"}.`,
      });
      await loadData();
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "Failed to update account status.",
      });
    } finally {
      setSaving(false);
    }
  }

  async function handleResetPassword(e: React.FormEvent) {
    e.preventDefault();
    if (!resetTargetId || !newPassword) return;
    setSaving(true);
    setFeedback(null);
    try {
      const res = await aegisApi.resetAdminUserPassword(resetTargetId, newPassword);
      setResetTargetId(null);
      setNewPassword("");
      setFeedback({ ok: true, text: res.detail });
      await loadData();
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "Password reset failed.",
      });
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-6">
      {feedback && (
        <div
          className={`rounded-xl border px-4 py-3 text-xs ${
            feedback.ok
              ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-200"
              : "border-red-500/40 bg-red-500/10 text-red-200"
          }`}
        >
          {feedback.text}
        </div>
      )}

      <div className="grid gap-6 xl:grid-cols-12">
        {/* Administrator Accounts List */}
        <div className="glass-panel rounded-2xl p-5 xl:col-span-7">
          <div className="flex items-center justify-between border-b border-slate-800 pb-3">
            <h2 className="flex items-center gap-2 text-sm font-bold text-white">
              <Shield className="h-4 w-4 text-sky-400" />
              Administrator Accounts ({admins.length})
            </h2>
            <span className="text-[11px] text-slate-400">Superuser Managed</span>
          </div>

          {loading ? (
            <p className="py-8 text-center text-xs text-slate-400">Loading administrator accounts...</p>
          ) : (
            <div className="mt-4 space-y-3">
              {admins.map((a) => (
                <div
                  key={a.id}
                  className={`rounded-xl border p-3.5 text-xs ${
                    a.is_active
                      ? "border-slate-700/80 bg-navy-950/75"
                      : "border-slate-800 bg-navy-950/40 opacity-70"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <span className="font-bold text-white">{a.full_name}</span>{" "}
                      <span className="font-mono text-slate-400">(@{a.username})</span>
                      <div className="mt-1 flex flex-wrap gap-1.5">
                        {a.is_superuser && (
                          <span className="rounded border border-sky-500/40 bg-sky-500/15 px-1.5 py-0.5 text-[10px] font-bold text-sky-300">
                            SUPERUSER
                          </span>
                        )}
                        <span
                          className={`rounded border px-1.5 py-0.5 text-[10px] font-bold ${
                            a.is_active
                              ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-300"
                              : "border-red-500/40 bg-red-500/15 text-red-300"
                          }`}
                        >
                          {a.is_active ? "ACTIVE" : "INACTIVE"}
                        </span>
                      </div>
                    </div>
                    <div className="flex items-center gap-1.5">
                      <button
                        onClick={() => {
                          setResetTargetId(resetTargetId === a.id ? null : a.id);
                          setNewPassword("");
                        }}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-700 px-2.5 py-1.5 text-[11px] text-sky-300 hover:border-sky-400"
                      >
                        <KeyRound className="h-3.5 w-3.5" /> Reset Password
                      </button>
                      <button
                        onClick={() => handleToggleActive(a)}
                        disabled={saving}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-700 px-2.5 py-1.5 text-[11px] text-amber-300 hover:border-amber-400"
                      >
                        <Power className="h-3.5 w-3.5" />
                        {a.is_active ? "Deactivate" : "Activate"}
                      </button>
                    </div>
                  </div>
                  <div className="mt-2 flex flex-wrap gap-4 text-[10px] text-slate-400">
                    <span>Email: {a.email || "—"}</span>
                    <span>
                      Last Login: {a.last_login ? new Date(a.last_login).toLocaleString() : "Never"}
                    </span>
                  </div>

                  {resetTargetId === a.id && (
                    <form
                      onSubmit={handleResetPassword}
                      className="mt-3 flex flex-wrap items-center gap-2 border-t border-slate-800 pt-3"
                    >
                      <input
                        type="password"
                        required
                        minLength={8}
                        value={newPassword}
                        onChange={(e) => setNewPassword(e.target.value)}
                        placeholder="New strong password (min 8 chars)"
                        className="flex-1 rounded-lg border border-slate-700 bg-navy-950 px-3 py-1.5 text-xs text-white"
                      />
                      <button
                        type="submit"
                        disabled={saving}
                        className="rounded-lg bg-sky-600 px-3 py-1.5 text-xs font-bold text-white hover:bg-sky-500"
                      >
                        Confirm Reset
                      </button>
                    </form>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Create New Admin Form */}
        <form
          onSubmit={handleCreateAdmin}
          className="glass-panel space-y-3 rounded-2xl p-5 xl:col-span-5"
        >
          <h3 className="flex items-center gap-2 text-sm font-bold text-white">
            <UserPlus className="h-4 w-4 text-sky-400" /> Create Administrator Account
          </h3>
          <p className="text-[11px] text-slate-400">
            Superuser-only provisioning. Passwords are validated and hashed server-side via Django
            PBKDF2; plaintext passwords are never stored or logged.
          </p>
          <input
            type="text"
            required
            minLength={3}
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            placeholder="Admin username"
            className="w-full rounded-xl border border-slate-700 bg-navy-950 px-3 py-2 text-xs text-white"
          />
          <input
            type="text"
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
            placeholder="Full name"
            className="w-full rounded-xl border border-slate-700 bg-navy-950 px-3 py-2 text-xs text-white"
          />
          <input
            type="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="Official email address"
            className="w-full rounded-xl border border-slate-700 bg-navy-950 px-3 py-2 text-xs text-white"
          />
          <input
            type="password"
            required
            minLength={8}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Initial strong password (min 8 chars)"
            className="w-full rounded-xl border border-slate-700 bg-navy-950 px-3 py-2 text-xs text-white"
          />
          <button
            type="submit"
            disabled={saving}
            className="w-full rounded-xl bg-sky-600 py-2.5 text-xs font-bold text-white hover:bg-sky-500 disabled:opacity-50"
          >
            {saving ? "Creating..." : "Create Administrator"}
          </button>
        </form>
      </div>

      {/* Audit Trail */}
      <div className="glass-panel rounded-2xl p-5">
        <h3 className="border-b border-slate-800 pb-3 text-sm font-bold text-white">
          Administrator Account Audit Trail ({auditLogs.length})
        </h3>
        {auditLogs.length === 0 ? (
          <p className="py-6 text-xs text-slate-500">No administrator lifecycle events recorded yet.</p>
        ) : (
          <div className="mt-3 space-y-2 text-xs">
            {auditLogs.map((log) => (
              <div
                key={log.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800 bg-navy-950/60 px-3 py-2"
              >
                <div>
                  <span className="font-mono font-bold text-sky-300">{log.action}</span>{" "}
                  <span className="text-slate-200">{log.detail}</span>
                  <span className="ml-2 text-[10px] text-slate-400">by @{log.actor_username}</span>
                </div>
                <span className="font-mono text-[10px] text-slate-500">
                  {new Date(log.created_at).toLocaleString()}
                </span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
