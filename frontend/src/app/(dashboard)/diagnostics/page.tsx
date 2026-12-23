"use client";

import React, { useCallback, useEffect, useState } from "react";
import { apiRequest, ApiError } from "@/lib/api";

interface Diagnostics {
  database: string;
  redis: string;
  encryption: string;
  active_bot_runtimes: number;
  telegram_limits: Record<string, number>;
  milestones: { id: string; name: string; status: string }[];
  config: Record<string, unknown>;
}

export default function DiagnosticsPage() {
  const [diag, setDiag] = useState<Diagnostics | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const data = await apiRequest<Diagnostics>("/diagnostics");
      setDiag(data);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load diagnostics");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">Help &amp; Diagnostics</h1>
          <p className="page-desc">Live service health, Telegram Bot API verified limits, and milestone checklist.</p>
        </div>
        <button type="button" className="btn btn-secondary btn-sm" onClick={load}>
          Re-check
        </button>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      {diag && (
        <>
          <div className="stats-grid">
            <div className="stat-card">
              <div className="stat-label">PostgreSQL</div>
              <div className="stat-value" style={{ fontSize: 20 }}>
                <span className={`badge ${diag.database === "ok" ? "badge-ok" : "badge-danger"}`}>{diag.database}</span>
              </div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Redis Queue</div>
              <div className="stat-value" style={{ fontSize: 20 }}>
                <span className={`badge ${diag.redis === "ok" ? "badge-ok" : "badge-warn"}`}>{diag.redis}</span>
              </div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Secret Encryption</div>
              <div className="stat-value" style={{ fontSize: 20 }}>
                <span className="badge badge-ok">{diag.encryption}</span>
              </div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Active Bot Runtimes</div>
              <div className="stat-value">{diag.active_bot_runtimes}</div>
            </div>
          </div>

          <div className="grid-2">
            <section className="panel">
              <h2 className="panel-title" style={{ marginBottom: 12 }}>Milestone Progress</h2>
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Milestone</th>
                      <th>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {diag.milestones.map((m) => (
                      <tr key={m.id}>
                        <td><strong>{m.id}</strong> — {m.name}</td>
                        <td>
                          <span className={`badge ${m.status === "TESTED" ? "badge-ok" : m.status === "IN PROGRESS" ? "badge-accent" : "badge-neutral"}`}>
                            {m.status}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>

            <section className="panel">
              <h2 className="panel-title" style={{ marginBottom: 12 }}>Verified Telegram Bot API Limits</h2>
              <ul className="note-list">
                <li>Hosted Bot API download cap: <strong>{diag.telegram_limits.hosted_bot_download_mb} MB</strong></li>
                <li>Hosted Bot API upload cap: <strong>{diag.telegram_limits.hosted_bot_upload_mb} MB</strong> (photos: {diag.telegram_limits.hosted_photo_upload_mb} MB)</li>
                <li>Message deletion window: <strong>{diag.telegram_limits.delete_message_window_hours} hours</strong></li>
                <li>Stars subscription period: <strong>{diag.telegram_limits.stars_subscription_period_seconds}s</strong> (30 days)</li>
                <li>Free bulk broadcast ceiling: <strong>~{diag.telegram_limits.bulk_broadcast_free_mps} msgs/sec</strong></li>
              </ul>
            </section>
          </div>
        </>
      )}
    </div>
  );
}
