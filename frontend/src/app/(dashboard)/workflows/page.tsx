"use client";

import React, { useCallback, useEffect, useState } from "react";
import { apiRequest, ApiError } from "@/lib/api";

interface BotOpt { id: number; name: string; role: string; }
interface WfNode {
  node_key: string;
  node_type: string;
  config: Record<string, unknown>;
  next_node_key?: string | null;
  fallback_node_key?: string | null;
  order_index: number;
}
interface WorkflowRow {
  id: number;
  bot_id: number;
  name: string;
  trigger_type: string;
  trigger_value: string;
  version: number;
  max_steps: number;
  is_enabled: boolean;
  nodes: WfNode[];
}
interface RunResult {
  execution_id: number;
  status: string;
  is_dry_run: boolean;
  steps_executed: number;
  trace: Array<Record<string, unknown>>;
}

export default function WorkflowsPage() {
  const [bots, setBots] = useState<BotOpt[]>([]);
  const [items, setItems] = useState<WorkflowRow[]>([]);
  const [triggers, setTriggers] = useState<string[]>(["start", "keyword", "form_submitted"]);
  const [botId, setBotId] = useState<number | "">("");
  const [name, setName] = useState("");
  const [triggerType, setTriggerType] = useState("start");
  const [maxSteps, setMaxSteps] = useState(15);
  const [sampleText, setSampleText] = useState("Welcome! Choose a course from the menu.");
  const [runUserId, setRunUserId] = useState("100001");
  const [trace, setTrace] = useState<RunResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [b, wf] = await Promise.all([
        apiRequest<BotOpt[]>("/bots"),
        apiRequest<{ items: WorkflowRow[]; allowed_trigger_types: string[] }>("/workflows"),
      ]);
      const working = b.filter((x) => x.role === "working");
      setBots(working.length ? working : b);
      setItems(wf.items);
      setTriggers(wf.allowed_trigger_types);
      if (botId === "" && (working.length ? working[0] : b[0])) {
        setBotId((working.length ? working[0] : b[0]).id);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load workflows");
    }
  }, [botId]);

  useEffect(() => { void load(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!botId) return;
    setError(null);
    setNotice(null);
    try {
      await apiRequest("/workflows", {
        method: "POST",
        body: JSON.stringify({
          bot_id: Number(botId),
          name,
          trigger_type: triggerType,
          max_steps: Number(maxSteps),
          is_enabled: true,
          nodes: [
            { node_key: "step_1", node_type: "send_message", config: { text: sampleText }, next_node_key: "step_2", order_index: 0 },
            { node_key: "step_2", node_type: "notify_owner", config: { message: `Workflow ${name} ran` }, next_node_key: null, order_index: 1 },
          ],
        }),
      });
      setName("");
      setNotice("Workflow created with safe predefined nodes and loop protection.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to create workflow");
    }
  };

  const dryRun = async (id: number) => {
    setError(null);
    try {
      const res = await apiRequest<RunResult>(`/workflows/${id}/run`, {
        method: "POST",
        body: JSON.stringify({ telegram_user_id: Number(runUserId) || 100001, dry_run: true, context: {} }),
      });
      setTrace(res);
      setNotice(`Dry-run #${res.execution_id} finished with status: ${res.status} (${res.steps_executed} steps).`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Dry-run failed");
    }
  };

  const remove = async (id: number) => {
    if (!window.confirm("Disable and archive this workflow?")) return;
    await apiRequest(`/workflows/${id}`, { method: "DELETE" });
    await load();
  };

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">Automation Workflows</h1>
          <p className="page-desc">Safe predefined node actions (no arbitrary code execution), branching, dry-run tracing, and automatic loop limits.</p>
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
            <input className="input" required placeholder="Workflow name" value={name} onChange={(e) => setName(e.target.value)} />
            <select className="select" value={triggerType} onChange={(e) => setTriggerType(e.target.value)}>
              {triggers.map((t) => <option key={t} value={t}>{t}</option>)}
            </select>
            <input type="number" min={1} max={100} className="input" placeholder="Max steps" value={maxSteps} onChange={(e) => setMaxSteps(Number(e.target.value))} />
          </div>
          <input className="input" placeholder="Initial send_message node preview text" value={sampleText} onChange={(e) => setSampleText(e.target.value)} />
          <div><button type="submit" className="btn btn-primary">Create workflow</button></div>
        </form>
      </section>

      <section className="panel">
        <div className="row" style={{ marginBottom: 12 }}>
          <span className="muted">Dry-run Telegram User ID:</span>
          <input className="input" style={{ maxWidth: 180 }} value={runUserId} onChange={(e) => setRunUserId(e.target.value)} />
        </div>
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Name</th><th>Trigger</th><th>Nodes / Max Steps</th><th>Status</th><th>Actions</th></tr></thead>
            <tbody>
              {items.length === 0 ? (
                <tr><td colSpan={5} className="muted">No workflows created yet.</td></tr>
              ) : items.map((w) => (
                <tr key={w.id}>
                  <td><strong>{w.name}</strong><div className="muted">v{w.version}</div></td>
                  <td className="mono">{w.trigger_type}</td>
                  <td>{w.nodes.length} nodes · max {w.max_steps}</td>
                  <td><span className={`badge ${w.is_enabled ? "badge-ok" : "badge-warn"}`}>{w.is_enabled ? "enabled" : "draft"}</span></td>
                  <td>
                    <div className="row">
                      <button type="button" className="btn btn-secondary btn-sm" onClick={() => dryRun(w.id)}>Dry-run</button>
                      <button type="button" className="btn btn-danger btn-sm" onClick={() => remove(w.id)}>Archive</button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {trace && (
        <section className="panel">
          <h3>Dry-run Execution Trace (#{trace.execution_id} — {trace.status})</h3>
          <pre className="mono" style={{ overflowX: "auto", fontSize: 12, marginTop: 8 }}>{JSON.stringify(trace.trace, null, 2)}</pre>
        </section>
      )}
    </div>
  );
}
