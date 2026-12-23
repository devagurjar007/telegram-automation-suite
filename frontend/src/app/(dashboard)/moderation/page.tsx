"use client";

import React, { useCallback, useEffect, useState } from "react";
import { apiRequest, ApiError } from "@/lib/api";

interface BotOpt { id: number; name: string; role: string; }
interface FilterRow { id: number; filter_type: string; action: string; config: Record<string, unknown>; is_enabled: boolean; }
interface EventRow { id: number; telegram_user_id: number; filter_type: string; action_taken: string; reason: string; created_at: string; }

export default function ModerationPage() {
  const [bots, setBots] = useState<BotOpt[]>([]);
  const [filters, setFilters] = useState<FilterRow[]>([]);
  const [events, setEvents] = useState<EventRow[]>([]);
  const [botId, setBotId] = useState<number | "">("");
  const [filterType, setFilterType] = useState("anti_link");
  const [action, setAction] = useState("delete");
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [b, f, ev] = await Promise.all([
        apiRequest<BotOpt[]>("/bots"),
        apiRequest<FilterRow[]>("/moderation/filters"),
        apiRequest<EventRow[]>("/moderation/events"),
      ]);
      const working = b.filter((x) => x.role === "working");
      setBots(working.length ? working : b);
      setFilters(f); setEvents(ev);
      if (botId === "" && (working.length ? working[0] : b[0])) setBotId((working.length ? working[0] : b[0]).id);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load moderation");
    }
  }, [botId]);

  useEffect(() => { void load(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const addFilter = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!botId) return;
    const defaultCfg = filterType === "anti_flood" ? { max_messages: 5, window_seconds: 10 } : filterType === "script_filter" ? { blocked_script: "cyrillic", confidence_threshold: 0.6 } : filterType === "anti_link" ? { allowlist: ["t.me/mychannel"] } : {};
    await apiRequest("/moderation/filters", {
      method: "POST",
      body: JSON.stringify({ bot_id: Number(botId), filter_type: filterType, action, config: defaultCfg }),
    });
    await load();
  };

  const toggle = async (id: number) => {
    await apiRequest(`/moderation/filters/${id}/toggle`, { method: "PATCH" });
    await load();
  };

  return (
    <div className="stack">
      <div className="page-header"><div><h1 className="page-title">Filters &amp; Moderation</h1><p className="page-desc">Owner and chat admins are always exempt. Script filters enforce confidence thresholds to avoid false positives.</p></div></div>
      {error && <div className="alert alert-error">{error}</div>}
      <form onSubmit={addFilter} className="panel row">
        <select className="select" value={botId} onChange={(e) => setBotId(e.target.value ? Number(e.target.value) : "")}>{bots.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</select>
        <select className="select" value={filterType} onChange={(e) => setFilterType(e.target.value)}>
          <option value="anti_link">Anti-link</option>
          <option value="anti_flood">Anti-flood</option>
          <option value="restricted_words">Restricted words</option>
          <option value="media_filter">Media filter</option>
          <option value="duplicate_message">Duplicate detection</option>
          <option value="script_filter">Script filter (threshold)</option>
          <option value="captcha">New-user captcha</option>
          <option value="force_join">Force-join check</option>
        </select>
        <select className="select" value={action} onChange={(e) => setAction(e.target.value)}>
          <option value="log">Log only</option>
          <option value="warn">Warn</option>
          <option value="delete">Delete</option>
          <option value="mute">Mute / Restrict</option>
          <option value="ban">Ban</option>
        </select>
        <button type="submit" className="btn btn-primary btn-sm">Add filter</button>
      </form>

      <div className="grid-2">
        <section className="panel">
          <h2 className="panel-title" style={{ marginBottom: 12 }}>Active filters ({filters.length})</h2>
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Type</th><th>Action</th><th>Toggle</th></tr></thead>
              <tbody>
                {filters.map((f) => (
                  <tr key={f.id}>
                    <td><strong>{f.filter_type}</strong></td>
                    <td><span className="badge badge-neutral">{f.action}</span></td>
                    <td><button type="button" className="btn btn-secondary btn-sm" onClick={() => toggle(f.id)}>{f.is_enabled ? "Disable" : "Enable"}</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
        <section className="panel">
          <h2 className="panel-title" style={{ marginBottom: 12 }}>Moderation events ({events.length})</h2>
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>User</th><th>Filter</th><th>Reason</th></tr></thead>
              <tbody>
                {events.map((ev) => (
                  <tr key={ev.id}><td className="mono">{ev.telegram_user_id}</td><td>{ev.filter_type}</td><td className="muted">{ev.reason}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </div>
  );
}
