"use client";

import React, { useCallback, useEffect, useState } from "react";
import { apiRequest, ApiError } from "@/lib/api";

interface BotOpt { id: number; name: string; role: string; }
interface BroadcastRow {
  id: number;
  title: string;
  status: string;
  messages_per_second: number;
  total_recipients: number;
  sent_count: number;
  failed_count: number;
  blocked_count: number;
  skipped_count: number;
}

export default function BroadcastPage() {
  const [bots, setBots] = useState<BotOpt[]>([]);
  const [items, setItems] = useState<BroadcastRow[]>([]);
  const [botId, setBotId] = useState<number | "">("");
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [mps, setMps] = useState(20);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [b, br] = await Promise.all([apiRequest<BotOpt[]>("/bots"), apiRequest<BroadcastRow[]>("/broadcasts")]);
      const working = b.filter((x) => x.role === "working");
      setBots(working.length ? working : b);
      setItems(br);
      if (botId === "" && (working.length ? working[0] : b[0])) setBotId((working.length ? working[0] : b[0]).id);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load broadcasts");
    }
  }, [botId]);

  useEffect(() => { void load(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!botId) return;
    setError(null);
    const res = await apiRequest<{ id: number; total_recipients: number; skipped_count: number }>("/broadcasts", {
      method: "POST",
      body: JSON.stringify({ bot_id: Number(botId), title, message_text: text, messages_per_second: Number(mps) }),
    });
    setTitle(""); setText("");
    setNotice(`Draft created with ${res.total_recipients} eligible recipients (${res.skipped_count} skipped due to opt-out/blocked/banned).`);
    await load();
  };

  const ctrl = async (id: number, action: string) => {
    if (action === "start" && !window.confirm("Start sending this broadcast to all eligible recipients?")) return;
    await apiRequest(`/broadcasts/${id}/${action}`, { method: "POST" });
    await load();
  };

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">Broadcast</h1>
          <p className="page-desc">Rate-limited (≤28 msgs/sec) announcements with opt-out respect, pause/resume/cancel, and observable delivery counts only.</p>
        </div>
      </div>
      {error && <div className="alert alert-error">{error}</div>}
      {notice && <div className="alert alert-ok">{notice}</div>}

      <section className="panel">
        <form onSubmit={create} className="stack">
          <div className="form-grid cols-2">
            <select className="select" value={botId} onChange={(e) => setBotId(e.target.value ? Number(e.target.value) : "")}>
              {bots.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
            </select>
            <input className="input" required placeholder="Broadcast title" value={title} onChange={(e) => setTitle(e.target.value)} />
            <input type="number" min={1} max={28} className="input" placeholder="Msgs / sec (max 28)" value={mps} onChange={(e) => setMps(Number(e.target.value))} />
          </div>
          <textarea className="textarea" required placeholder="Announcement message (users can send /unsubscribe anytime)…" value={text} onChange={(e) => setText(e.target.value)} />
          <div><button type="submit" className="btn btn-primary">Create broadcast draft</button></div>
        </form>
      </section>

      <section className="panel">
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Title</th><th>Status</th><th>Sent / Fail / Block / Skip</th><th>Actions</th></tr></thead>
            <tbody>
              {items.map((b) => (
                <tr key={b.id}>
                  <td><strong>{b.title}</strong><div className="muted">{b.total_recipients} targeted · {b.messages_per_second}/s</div></td>
                  <td><span className={`badge ${b.status === "completed" ? "badge-ok" : b.status === "paused" ? "badge-warn" : b.status === "cancelled" ? "badge-danger" : "badge-accent"}`}>{b.status}</span></td>
                  <td className="mono">{b.sent_count} / {b.failed_count} / {b.blocked_count} / {b.skipped_count}</td>
                  <td>
                    <div className="row">
                      {b.status === "draft" && <button type="button" className="btn btn-primary btn-sm" onClick={() => ctrl(b.id, "start")}>Start</button>}
                      {b.status === "running" && <button type="button" className="btn btn-secondary btn-sm" onClick={() => ctrl(b.id, "pause")}>Pause</button>}
                      {b.status === "paused" && <button type="button" className="btn btn-primary btn-sm" onClick={() => ctrl(b.id, "resume")}>Resume</button>}
                      {b.failed_count > 0 && <button type="button" className="btn btn-secondary btn-sm" onClick={() => ctrl(b.id, "retry")}>Retry failed</button>}
                      {b.status !== "cancelled" && b.status !== "completed" && <button type="button" className="btn btn-danger btn-sm" onClick={() => ctrl(b.id, "cancel")}>Cancel</button>}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
