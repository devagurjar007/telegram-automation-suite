"use client";

import React, { useCallback, useEffect, useState } from "react";
import { apiRequest, ApiError } from "@/lib/api";

interface BotOpt { id: number; name: string; role: string; }
interface RuleItem {
  id: number;
  bot_id: number;
  name: string;
  match_type: string;
  triggers: string[];
  priority: number;
  language: string;
  response_text: string;
  active_from_hhmm: string | null;
  active_to_hhmm: string | null;
  is_enabled: boolean;
  hit_count: number;
}
interface LogItem {
  id: number;
  rule_id: number;
  telegram_user_id: number;
  matched_text: string;
  matched_trigger: string;
  created_at: string;
}

export default function AutoRepliesPage() {
  const [bots, setBots] = useState<BotOpt[]>([]);
  const [rules, setRules] = useState<RuleItem[]>([]);
  const [logs, setLogs] = useState<LogItem[]>([]);
  const [botId, setBotId] = useState<number | "">("");
  const [name, setName] = useState("");
  const [matchType, setMatchType] = useState<"contains" | "exact" | "command" | "fallback">("contains");
  const [triggersText, setTriggersText] = useState("price, fee, fees");
  const [priority, setPriority] = useState(100);
  const [language, setLanguage] = useState<"any" | "en" | "hi">("any");
  const [responseText, setResponseText] = useState("");
  const [testText, setTestText] = useState("");
  const [testResult, setTestResult] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [b, r, l] = await Promise.all([
        apiRequest<BotOpt[]>("/bots"),
        apiRequest<RuleItem[]>("/auto-replies"),
        apiRequest<LogItem[]>("/auto-replies/logs?limit=25"),
      ]);
      const working = b.filter((x) => x.role === "working");
      setBots(working.length ? working : b);
      setRules(r);
      setLogs(l);
      if (botId === "" && (working.length ? working[0] : b[0])) {
        setBotId((working.length ? working[0] : b[0]).id);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load auto-replies");
    }
  }, [botId]);

  useEffect(() => { void load(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (botId === "") { setError("Register a working bot first."); return; }
    setError(null); setNotice(null);
    try {
      await apiRequest("/auto-replies", {
        method: "POST",
        body: JSON.stringify({
          bot_id: Number(botId),
          name,
          match_type: matchType,
          triggers: matchType === "fallback" ? [] : triggersText.split(",").map((t) => t.trim()).filter(Boolean),
          priority: Number(priority),
          language,
          response_text: responseText,
        }),
      });
      setName(""); setResponseText("");
      setNotice("Auto-reply rule created.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not create rule");
    }
  };

  const handleTest = async () => {
    if (botId === "" || !testText.trim()) return;
    const res = await apiRequest<{ matched: boolean; trigger: string | null; rule: RuleItem | null }>(
      "/auto-replies/test",
      {
        method: "POST",
        body: JSON.stringify({ bot_id: Number(botId), sample_text: testText }),
      }
    );
    setTestResult(
      res.matched && res.rule
        ? `Matched "${res.rule.name}" via trigger "${res.trigger}" → ${res.rule.response_text}`
        : "No enabled rule matched this message."
    );
  };

  const toggle = async (r: RuleItem) => {
    await apiRequest(`/auto-replies/${r.id}`, {
      method: "PATCH",
      body: JSON.stringify({ is_enabled: !r.is_enabled }),
    });
    await load();
  };

  const remove = async (id: number) => {
    if (!window.confirm("Delete this auto-reply rule?")) return;
    await apiRequest(`/auto-replies/${id}`, { method: "DELETE" });
    await load();
  };

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">Automatic Replies</h1>
          <p className="page-desc">Priority-ordered keyword, command &amp; fallback rules with loop prevention and live rule testing.</p>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}
      {notice && <div className="alert alert-ok">{notice}</div>}

      <div className="grid-2">
        <section className="panel">
          <h2 className="panel-title" style={{ marginBottom: 12 }}>Create rule</h2>
          <form onSubmit={handleCreate} className="stack">
            <div className="form-grid cols-2">
              <div className="field">
                <label htmlFor="ar-bot">Bot</label>
                <select id="ar-bot" className="select" value={botId} onChange={(e) => setBotId(e.target.value ? Number(e.target.value) : "")}>
                  {bots.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
                </select>
              </div>
              <div className="field">
                <label htmlFor="ar-name">Rule name</label>
                <input id="ar-name" className="input" required value={name} onChange={(e) => setName(e.target.value)} placeholder="Course Fees Reply" />
              </div>
              <div className="field">
                <label htmlFor="ar-type">Match type</label>
                <select id="ar-type" className="select" value={matchType} onChange={(e) => setMatchType(e.target.value as typeof matchType)}>
                  <option value="contains">Contains phrase</option>
                  <option value="exact">Exact match</option>
                  <option value="command">Command (/price)</option>
                  <option value="fallback">Default fallback</option>
                </select>
              </div>
              <div className="field">
                <label htmlFor="ar-prio">Priority (lower runs first)</label>
                <input id="ar-prio" type="number" className="input" value={priority} onChange={(e) => setPriority(Number(e.target.value))} />
              </div>
            </div>
            {matchType !== "fallback" && (
              <div className="field">
                <label htmlFor="ar-trig">Triggers (comma-separated)</label>
                <input id="ar-trig" className="input" value={triggersText} onChange={(e) => setTriggersText(e.target.value)} />
              </div>
            )}
            <div className="field">
              <label htmlFor="ar-lang">Language filter</label>
              <select id="ar-lang" className="select" value={language} onChange={(e) => setLanguage(e.target.value as typeof language)}>
                <option value="any">Any language</option>
                <option value="en">English</option>
                <option value="hi">हिंदी (Hindi)</option>
              </select>
            </div>
            <div className="field">
              <label htmlFor="ar-resp">Reply message</label>
              <textarea id="ar-resp" className="textarea" required value={responseText} onChange={(e) => setResponseText(e.target.value)} />
            </div>
            <button type="submit" className="btn btn-primary">Save rule</button>
          </form>
        </section>

        <section className="panel stack">
          <h2 className="panel-title">Rule Tester (Preview Mode)</h2>
          <div className="row">
            <input className="input" style={{ flex: 1 }} placeholder="Type a sample student message…" value={testText} onChange={(e) => setTestText(e.target.value)} />
            <button type="button" className="btn btn-secondary" onClick={handleTest}>Test</button>
          </div>
          {testResult && <div className="alert alert-info">{testResult}</div>}

          <h2 className="panel-title" style={{ marginTop: 12 }}>Recent executions ({logs.length})</h2>
          {logs.length === 0 ? (
            <p className="muted">No auto-replies have fired yet.</p>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>User ID</th><th>Trigger</th><th>Text</th></tr></thead>
                <tbody>
                  {logs.slice(0, 8).map((l) => (
                    <tr key={l.id}>
                      <td className="mono">{l.telegram_user_id}</td>
                      <td className="mono">{l.matched_trigger}</td>
                      <td className="muted">{l.matched_text.slice(0, 40)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>

      <section className="panel">
        <h2 className="panel-title" style={{ marginBottom: 12 }}>Configured rules ({rules.length})</h2>
        {rules.length === 0 ? (
          <div className="empty-state"><h3>No rules yet</h3><p>Add a keyword, command, or fallback rule above.</p></div>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Priority</th><th>Name / Type</th><th>Triggers</th><th>Hits</th><th>Actions</th></tr></thead>
              <tbody>
                {rules.map((r) => (
                  <tr key={r.id}>
                    <td className="mono">{r.priority}</td>
                    <td><strong>{r.name}</strong><div className="muted">{r.match_type} · {r.language}</div></td>
                    <td className="mono">{r.triggers.join(", ") || "fallback"}</td>
                    <td>{r.hit_count}</td>
                    <td>
                      <div className="row">
                        <button type="button" className="btn btn-secondary btn-sm" onClick={() => toggle(r)}>{r.is_enabled ? "Disable" : "Enable"}</button>
                        <button type="button" className="btn btn-danger btn-sm" onClick={() => remove(r.id)}>Delete</button>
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
