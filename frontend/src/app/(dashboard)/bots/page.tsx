"use client";

import React, { useCallback, useEffect, useState } from "react";
import { apiRequest, ApiError } from "@/lib/api";
import { useApp } from "@/lib/theme";

interface BotRecord {
  id: number;
  public_id: string;
  name: string;
  role: string;
  telegram_bot_id: number | null;
  username: string | null;
  token_masked: string;
  mode: string;
  status: string;
  is_enabled: boolean;
  webhook_path: string;
  last_verified_at: string | null;
  last_update_at: string | null;
  last_error: string | null;
}

export default function ConnectedBotsPage() {
  const { user, lang } = useApp();
  const [bots, setBots] = useState<BotRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Add bot form
  const [name, setName] = useState("");
  const [role, setRole] = useState<"control" | "working">("working");
  const [botToken, setBotToken] = useState("");
  const [mode, setMode] = useState<"polling" | "webhook">("polling");
  const [verifyNow, setVerifyNow] = useState(true);
  const [submitting, setSubmitting] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await apiRequest<BotRecord[]>("/bots");
      setBots(data);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load bots");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    setSubmitting(true);
    try {
      await apiRequest<BotRecord>("/bots", {
        method: "POST",
        body: JSON.stringify({
          name,
          role,
          bot_token: botToken,
          mode,
          verify_with_telegram: verifyNow,
        }),
      });
      setName("");
      setBotToken("");
      setNotice("Bot registered securely. Token is encrypted at rest and never displayed.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not register bot");
    } finally {
      setSubmitting(false);
    }
  };

  const handleVerify = async (botId: number) => {
    setError(null);
    setNotice(null);
    try {
      await apiRequest(`/bots/${botId}/verify`, { method: "POST" });
      setNotice("Bot verified successfully with Telegram.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Verification failed");
    }
  };

  const handleToggle = async (bot: BotRecord) => {
    setError(null);
    try {
      await apiRequest(`/bots/${bot.id}`, {
        method: "PATCH",
        body: JSON.stringify({ is_enabled: !bot.is_enabled }),
      });
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Update failed");
    }
  };

  const handleDelete = async (bot: BotRecord) => {
    if (!window.confirm(`Remove bot "${bot.name}" from the registry? This disables update processing.`)) {
      return;
    }
    setError(null);
    try {
      await apiRequest(`/bots/${bot.id}`, { method: "DELETE" });
      setNotice(`Removed ${bot.name}.`);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Delete failed");
    }
  };

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">
            {lang === "hi" ? "कनेक्टेड बॉट्स" : "Connected Bots"}
          </h1>
          <p className="page-desc">
            Register your private Owner Control Bot and one or more personal working bots. Tokens are Fernet-encrypted and never returned by the API.
          </p>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}
      {notice && <div className="alert alert-ok">{notice}</div>}

      {user?.is_owner && (
        <section className="panel">
          <div className="panel-header">
            <h2 className="panel-title">Register a personal bot</h2>
          </div>
          <form onSubmit={handleCreate} className="stack">
            <div className="form-grid cols-2">
              <div className="field">
                <label htmlFor="bot-name">Display name</label>
                <input
                  id="bot-name"
                  className="input"
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="e.g. Exam Prep Working Bot"
                />
              </div>
              <div className="field">
                <label htmlFor="bot-role">Bot role</label>
                <select
                  id="bot-role"
                  className="select"
                  value={role}
                  onChange={(e) => setRole(e.target.value as "control" | "working")}
                >
                  <option value="working">Working Bot (Students / Customers)</option>
                  <option value="control">Owner Control Bot (Private)</option>
                </select>
              </div>
              <div className="field">
                <label htmlFor="bot-token">BotFather Token (encrypted at rest)</label>
                <input
                  id="bot-token"
                  type="password"
                  className="input mono"
                  required
                  autoComplete="off"
                  value={botToken}
                  onChange={(e) => setBotToken(e.target.value)}
                  placeholder="1234567890:AA..."
                />
              </div>
              <div className="field">
                <label htmlFor="bot-mode">Update delivery mode</label>
                <select
                  id="bot-mode"
                  className="select"
                  value={mode}
                  onChange={(e) => setMode(e.target.value as "polling" | "webhook")}
                >
                  <option value="polling">Polling (local development)</option>
                  <option value="webhook">Webhook (requires HTTPS base URL)</option>
                </select>
              </div>
            </div>

            <label className="checkbox-row">
              <input
                type="checkbox"
                checked={verifyNow}
                onChange={(e) => setVerifyNow(e.target.checked)}
              />
              Verify token live with Telegram <span className="mono">getMe</span> before saving
            </label>

            <div>
              <button type="submit" className="btn btn-primary" disabled={submitting}>
                {submitting ? "Registering…" : "Register bot"}
              </button>
            </div>
          </form>
        </section>
      )}

      <section className="panel">
        <div className="panel-header">
          <h2 className="panel-title">Registered bots ({bots.length})</h2>
          <button type="button" className="btn btn-secondary btn-sm" onClick={load}>
            Refresh
          </button>
        </div>

        {loading ? (
          <p className="muted">Loading bots…</p>
        ) : bots.length === 0 ? (
          <div className="empty-state">
            <h3>No bots connected yet</h3>
            <p>Create a bot with @BotFather and register it above to start capturing users and updates.</p>
          </div>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Name / Username</th>
                  <th>Role</th>
                  <th>Masked Token</th>
                  <th>Mode / Status</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {bots.map((bot) => (
                  <tr key={bot.id}>
                    <td>
                      <div style={{ fontWeight: 600 }}>{bot.name}</div>
                      <div className="muted">{bot.username ? `@${bot.username}` : "Unverified"}</div>
                      {bot.last_error && (
                        <div className="muted" style={{ color: "var(--danger)" }}>{bot.last_error}</div>
                      )}
                    </td>
                    <td>
                      <span className={`badge ${bot.role === "control" ? "badge-accent" : "badge-neutral"}`}>
                        {bot.role}
                      </span>
                    </td>
                    <td className="mono">{bot.token_masked}</td>
                    <td>
                      <div className="row">
                        <span className={`badge ${bot.status === "active" ? "badge-ok" : bot.status === "error" ? "badge-danger" : "badge-warn"}`}>
                          {bot.status}
                        </span>
                        <span className="badge badge-neutral">{bot.mode}</span>
                      </div>
                    </td>
                    <td>
                      <div className="row">
                        <button type="button" className="btn btn-secondary btn-sm" onClick={() => handleVerify(bot.id)}>
                          Verify
                        </button>
                        <button type="button" className="btn btn-secondary btn-sm" onClick={() => handleToggle(bot)}>
                          {bot.is_enabled ? "Disable" : "Enable"}
                        </button>
                        {user?.is_owner && (
                          <button type="button" className="btn btn-danger btn-sm" onClick={() => handleDelete(bot)}>
                            Remove
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
