"use client";

import React, { useCallback, useEffect, useState } from "react";
import { apiRequest, ApiError } from "@/lib/api";

interface LogRow {
  id: number;
  actor_label: string;
  actor_telegram_id: number | null;
  action: string;
  target_type: string;
  target_id: string;
  details: Record<string, unknown>;
  ip_address: string | null;
  created_at: string;
}

export default function ActivityLogsPage() {
  const [logs, setLogs] = useState<LogRow[]>([]);
  const [total, setTotal] = useState(0);
  const [actionFilter, setActionFilter] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async (action = actionFilter) => {
    setLoading(true);
    setError(null);
    try {
      const qs = new URLSearchParams({ limit: "80" });
      if (action.trim()) qs.set("action", action.trim());
      const res = await apiRequest<{ items: LogRow[]; total: number }>(`/activity-logs?${qs.toString()}`);
      setLogs(res.items);
      setTotal(res.total);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load activity logs");
    } finally {
      setLoading(false);
    }
  }, [actionFilter]);

  useEffect(() => {
    void load("");
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">Activity Logs ({total})</h1>
          <p className="page-desc">Immutable audit trail with automatic secret and bot-token redaction.</p>
        </div>
        <form className="row" onSubmit={(e) => { e.preventDefault(); void load(actionFilter); }}>
          <input
            className="input mono"
            style={{ minHeight: 38, width: 220 }}
            placeholder="Filter action (e.g. bot.registered)"
            value={actionFilter}
            onChange={(e) => setActionFilter(e.target.value)}
          />
          <button type="submit" className="btn btn-secondary btn-sm">Filter</button>
        </form>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      <section className="panel">
        {loading ? (
          <p className="muted">Loading audit logs…</p>
        ) : logs.length === 0 ? (
          <div className="empty-state">
            <h3>No logs matched</h3>
            <p>Sensitive owner and staff actions appear here automatically.</p>
          </div>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Time (IST)</th>
                  <th>Action</th>
                  <th>Actor</th>
                  <th>Target</th>
                  <th>Details</th>
                </tr>
              </thead>
              <tbody>
                {logs.map((row) => (
                  <tr key={row.id}>
                    <td className="muted" style={{ whiteSpace: "nowrap" }}>
                      {new Date(row.created_at).toLocaleString("en-IN", {
                        timeZone: "Asia/Kolkata",
                        dateStyle: "short",
                        timeStyle: "medium",
                      })}
                    </td>
                    <td className="mono">{row.action}</td>
                    <td>{row.actor_label}</td>
                    <td className="mono">{row.target_type}:{row.target_id}</td>
                    <td className="mono muted">{JSON.stringify(row.details)}</td>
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
