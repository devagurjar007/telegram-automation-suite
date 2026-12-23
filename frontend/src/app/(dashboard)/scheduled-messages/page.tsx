"use client";

import React, { useCallback, useEffect, useState } from "react";
import { apiRequest, ApiError } from "@/lib/api";

interface BotOpt { id: number; name: string; role: string; }
interface JobRow { id: number; title: string; job_type: string; recurrence: string; timezone: string; next_run_at: string; status: string; }

export default function ScheduledMessagesPage() {
  const [bots, setBots] = useState<BotOpt[]>([]);
  const [jobs, setJobs] = useState<JobRow[]>([]);
  const [botId, setBotId] = useState<number | "">("");
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [recurrence, setRecurrence] = useState("once");
  const [nextRun, setNextRun] = useState("");
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [b, j] = await Promise.all([apiRequest<BotOpt[]>("/bots"), apiRequest<JobRow[]>("/scheduled-jobs")]);
      const working = b.filter((x) => x.role === "working");
      setBots(working.length ? working : b);
      setJobs(j);
      if (botId === "" && (working.length ? working[0] : b[0])) setBotId((working.length ? working[0] : b[0]).id);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load scheduled jobs");
    }
  }, [botId]);

  useEffect(() => { void load(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!botId || !nextRun) return;
    await apiRequest("/scheduled-jobs", {
      method: "POST",
      body: JSON.stringify({
        bot_id: Number(botId),
        title,
        message_text: text,
        recurrence,
        timezone: "Asia/Kolkata",
        next_run_at: new Date(nextRun).toISOString(),
      }),
    });
    setTitle(""); setText(""); setNextRun("");
    await load();
  };

  const cancel = async (id: number) => {
    await apiRequest(`/scheduled-jobs/${id}`, { method: "DELETE" });
    await load();
  };

  return (
    <div className="stack">
      <div className="page-header"><div><h1 className="page-title">Scheduled Messages &amp; Reminders</h1><p className="page-desc">One-time, daily, and weekly study reminders in Asia/Kolkata timezone.</p></div></div>
      {error && <div className="alert alert-error">{error}</div>}
      <form onSubmit={create} className="panel stack">
        <div className="form-grid cols-2">
          <select className="select" value={botId} onChange={(e) => setBotId(e.target.value ? Number(e.target.value) : "")}>{bots.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</select>
          <input className="input" required placeholder="Reminder title" value={title} onChange={(e) => setTitle(e.target.value)} />
          <select className="select" value={recurrence} onChange={(e) => setRecurrence(e.target.value)}>
            <option value="once">One-time</option>
            <option value="daily">Daily</option>
            <option value="weekly">Weekly</option>
          </select>
          <input type="datetime-local" className="input" required value={nextRun} onChange={(e) => setNextRun(e.target.value)} />
        </div>
        <textarea className="textarea" required placeholder="Reminder message…" value={text} onChange={(e) => setText(e.target.value)} />
        <div><button type="submit" className="btn btn-primary">Schedule</button></div>
      </form>
      <section className="panel">
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Title</th><th>Recurrence</th><th>Next Run (IST)</th><th>Status</th><th>Action</th></tr></thead>
            <tbody>
              {jobs.map((j) => (
                <tr key={j.id}>
                  <td><strong>{j.title}</strong></td>
                  <td><span className="badge badge-neutral">{j.recurrence}</span></td>
                  <td className="muted">{new Date(j.next_run_at).toLocaleString("en-IN", { timeZone: j.timezone })}</td>
                  <td><span className="badge badge-accent">{j.status}</span></td>
                  <td><button type="button" className="btn btn-danger btn-sm" onClick={() => cancel(j.id)}>Cancel</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
