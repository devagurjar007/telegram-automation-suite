"use client";

import React, { useCallback, useEffect, useState } from "react";
import { apiRequest, ApiError } from "@/lib/api";

interface TestItem {
  id: number;
  title: string;
  duration_minutes: number;
  marks_per_question: number;
  negative_marks: number;
  max_attempts: number;
  instant_result: boolean;
  leaderboard_enabled: boolean;
  status: string;
}

export default function QuizBuilderPage() {
  const [tests, setTests] = useState<TestItem[]>([]);
  const [title, setTitle] = useState("");
  const [duration, setDuration] = useState(30);
  const [marks, setMarks] = useState(2);
  const [neg, setNeg] = useState(0.5);
  const [leaderboard, setLeaderboard] = useState(false);
  const [instant, setInstant] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    try { setTests(await apiRequest<TestItem[]>("/tests")); }
    catch (err) { setError(err instanceof ApiError ? err.message : "Failed to load tests"); }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null); setNotice(null);
    await apiRequest("/tests", {
      method: "POST",
      body: JSON.stringify({
        title,
        duration_minutes: Number(duration),
        marks_per_question: Number(marks),
        negative_marks: Number(neg),
        instant_result: instant,
        leaderboard_enabled: leaderboard,
        status: "published",
      }),
    });
    setTitle(""); setNotice("Timed mock test created (server-side timer & grading enforced).");
    await load();
  };

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">Quiz &amp; Mock Test Builder</h1>
          <p className="page-desc">Configure server-enforced timers, negative marking, attempt limits, and answer-key release gating.</p>
        </div>
      </div>
      {error && <div className="alert alert-error">{error}</div>}
      {notice && <div className="alert alert-ok">{notice}</div>}

      <section className="panel">
        <form onSubmit={handleCreate} className="stack">
          <div className="form-grid cols-2">
            <input className="input" required placeholder="Test title (e.g. Weekly Polity Mock #1)" value={title} onChange={(e) => setTitle(e.target.value)} />
            <input type="number" min={1} className="input" placeholder="Duration (minutes)" value={duration} onChange={(e) => setDuration(Number(e.target.value))} />
            <input type="number" step="0.5" min={0.5} className="input" placeholder="Marks per question" value={marks} onChange={(e) => setMarks(Number(e.target.value))} />
            <input type="number" step="0.25" min={0} className="input" placeholder="Negative marking" value={neg} onChange={(e) => setNeg(Number(e.target.value))} />
          </div>
          <div className="row">
            <label className="checkbox-row"><input type="checkbox" checked={instant} onChange={(e) => setInstant(e.target.checked)} /> Instant result &amp; answer key after submit</label>
            <label className="checkbox-row"><input type="checkbox" checked={leaderboard} onChange={(e) => setLeaderboard(e.target.checked)} /> Enable batch leaderboard</label>
          </div>
          <div><button type="submit" className="btn btn-primary">Create test</button></div>
        </form>
      </section>

      <section className="panel">
        <h2 className="panel-title" style={{ marginBottom: 12 }}>Tests ({tests.length})</h2>
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Title</th><th>Timer</th><th>Marking</th><th>Status</th></tr></thead>
            <tbody>
              {tests.map((t) => (
                <tr key={t.id}>
                  <td><strong>{t.title}</strong></td>
                  <td>{t.duration_minutes} min</td>
                  <td>+{t.marks_per_question} / -{t.negative_marks}</td>
                  <td><span className={`badge ${t.status === "published" ? "badge-ok" : "badge-neutral"}`}>{t.status}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
