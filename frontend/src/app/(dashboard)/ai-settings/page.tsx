"use client";

import React, { useCallback, useEffect, useState } from "react";
import { apiRequest, ApiError } from "@/lib/api";

interface AIStatusResponse {
  policy: {
    enabled: boolean;
    configured: boolean;
    provider: string;
    api_key_present: boolean;
    forbidden_autonomous_actions: string[];
  };
  logs: Array<{
    id: number;
    provider: string;
    task_type: string;
    prompt_excerpt: string;
    status: string;
    citations: string[];
    error_message: string | null;
    created_at: string;
  }>;
}

export default function AISettingsPage() {
  const [data, setData] = useState<AIStatusResponse | null>(null);
  const [taskType, setTaskType] = useState("draft_reply");
  const [prompt, setPrompt] = useState("Summarize exam registration steps for a student.");
  const [result, setResult] = useState<Record<string, unknown> | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setData(await apiRequest<AIStatusResponse>("/ai/status"));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Owner-only access required");
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const runTest = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      const res = await apiRequest<Record<string, unknown>>("/ai/test", {
        method: "POST",
        body: JSON.stringify({ task_type: taskType, prompt }),
      });
      setResult(res);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "AI policy test failed");
    }
  };

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">Integrations / AI Assistant</h1>
          <p className="page-desc">Optional pluggable AI interface. Disabled until AI_ENABLED=true and AI_API_KEY are set in server env. Strictly blocked from sensitive autonomous actions.</p>
        </div>
      </div>
      {error && <div className="alert alert-error">{error}</div>}

      {data && (
        <section className="panel">
          <div className="stats-grid">
            <div className="stat-card"><span className="muted">AI Status</span><strong>{data.policy.configured ? "Active" : "Disabled"}</strong></div>
            <div className="stat-card"><span className="muted">Provider</span><strong className="mono">{data.policy.provider}</strong></div>
            <div className="stat-card"><span className="muted">API Key Present</span><strong>{data.policy.api_key_present ? "Yes" : "No"}</strong></div>
          </div>
          <p className="muted" style={{ marginTop: 12 }}>
            <strong>Blocked autonomous actions:</strong> {data.policy.forbidden_autonomous_actions.join(", ")}
          </p>
        </section>
      )}

      <section className="panel">
        <h3 style={{ marginBottom: 12 }}>Test Policy Guard & RAG Citations</h3>
        <form onSubmit={runTest} className="stack">
          <select className="select" value={taskType} onChange={(e) => setTaskType(e.target.value)} style={{ maxWidth: 260 }}>
            <option value="draft_reply">draft_reply (safe)</option>
            <option value="summarize_notes">summarize_notes (safe)</option>
            <option value="refund">refund (must block)</option>
            <option value="ban_user">ban_user (must block)</option>
            <option value="mass_broadcast">mass_broadcast (must block)</option>
          </select>
          <textarea className="textarea" required value={prompt} onChange={(e) => setPrompt(e.target.value)} />
          <div><button type="submit" className="btn btn-primary">Run policy check</button></div>
        </form>
        {result && (
          <pre className="mono" style={{ overflowX: "auto", fontSize: 12, marginTop: 12 }}>{JSON.stringify(result, null, 2)}</pre>
        )}
      </section>

      {data && (
        <section className="panel">
          <h3 style={{ marginBottom: 12 }}>AI Audit Log</h3>
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Task</th><th>Status</th><th>Prompt</th><th>Citations</th></tr></thead>
              <tbody>
                {data.logs.length === 0 ? (
                  <tr><td colSpan={4} className="muted">No AI requests logged yet.</td></tr>
                ) : data.logs.map((l) => (
                  <tr key={l.id}>
                    <td className="mono">{l.task_type}</td>
                    <td><span className={`badge ${l.status === "blocked" ? "badge-danger" : l.status === "completed" ? "badge-ok" : "badge-warn"}`}>{l.status}</span></td>
                    <td>{l.prompt_excerpt}</td>
                    <td className="mono">{l.citations.join(", ") || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}
