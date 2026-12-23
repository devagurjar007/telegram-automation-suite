"use client";

import React, { useCallback, useEffect, useState } from "react";
import { apiRequest, ApiError } from "@/lib/api";

interface BotOpt { id: number; name: string; role: string; }
interface MenuOpt { id: number; bot_id: number; name: string; }
interface WelcomeItem {
  id: number;
  bot_id: number;
  name: string;
  audience: string;
  audience_tag_slug: string | null;
  language: string;
  text: string;
  open_menu_id: number | null;
  status: string;
  version: number;
  is_default: boolean;
}

export default function WelcomeMessagesPage() {
  const [bots, setBots] = useState<BotOpt[]>([]);
  const [menus, setMenus] = useState<MenuOpt[]>([]);
  const [welcomes, setWelcomes] = useState<WelcomeItem[]>([]);
  const [botId, setBotId] = useState<number | "">("");
  const [name, setName] = useState("");
  const [audience, setAudience] = useState<"new" | "returning" | "tag" | "all">("new");
  const [tagSlug, setTagSlug] = useState("");
  const [language, setLanguage] = useState<"en" | "hi" | "any">("en");
  const [text, setText] = useState("Namaste {first_name}! Welcome via {ref}. Choose an option below.");
  const [openMenuId, setOpenMenuId] = useState<number | "">("");
  const [isDefault, setIsDefault] = useState(true);
  const [previewText, setPreviewText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [b, m, w] = await Promise.all([
        apiRequest<BotOpt[]>("/bots"),
        apiRequest<MenuOpt[]>("/menus"),
        apiRequest<WelcomeItem[]>("/welcomes"),
      ]);
      const working = b.filter((x) => x.role === "working");
      setBots(working.length ? working : b);
      setMenus(m);
      setWelcomes(w);
      if (botId === "" && (working.length ? working[0] : b[0])) {
        setBotId((working.length ? working[0] : b[0]).id);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load welcome messages");
    }
  }, [botId]);

  useEffect(() => { void load(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const handlePreview = async () => {
    try {
      const res = await apiRequest<{ rendered_text: string }>("/welcomes/preview", {
        method: "POST",
        body: JSON.stringify({ text }),
      });
      setPreviewText(res.rendered_text);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Preview failed");
    }
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (botId === "") { setError("Register a working bot first."); return; }
    setError(null); setNotice(null);
    try {
      await apiRequest("/welcomes", {
        method: "POST",
        body: JSON.stringify({
          bot_id: Number(botId),
          name,
          audience,
          audience_tag_slug: audience === "tag" ? tagSlug.trim() || null : null,
          language,
          text,
          open_menu_id: openMenuId === "" ? null : Number(openMenuId),
          is_default: isDefault,
        }),
      });
      setName("");
      setNotice("Draft saved. Publish it below when ready.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save welcome message");
    }
  };

  const setStatus = async (item: WelcomeItem, status: "published" | "disabled" | "draft") => {
    try {
      await apiRequest(`/welcomes/${item.id}`, {
        method: "PATCH",
        body: JSON.stringify({ status }),
      });
      setNotice(`Updated "${item.name}" → ${status}.`);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Status update failed");
    }
  };

  const remove = async (item: WelcomeItem) => {
    if (!window.confirm(`Delete welcome message "${item.name}"?`)) return;
    await apiRequest(`/welcomes/${item.id}`, { method: "DELETE" });
    await load();
  };

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">Welcome Message Editor</h1>
          <p className="page-desc">Draft, preview, version, and publish segmented /start messages for English &amp; Hindi students.</p>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}
      {notice && <div className="alert alert-ok">{notice}</div>}

      <div className="grid-2">
        <section className="panel">
          <h2 className="panel-title" style={{ marginBottom: 14 }}>Create draft</h2>
          <form onSubmit={handleCreate} className="stack">
            <div className="form-grid cols-2">
              <div className="field">
                <label htmlFor="wm-bot">Bot</label>
                <select id="wm-bot" className="select" value={botId} onChange={(e) => setBotId(e.target.value ? Number(e.target.value) : "")}>
                  {bots.length === 0 && <option value="">No bots yet</option>}
                  {bots.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
                </select>
              </div>
              <div className="field">
                <label htmlFor="wm-name">Rule name</label>
                <input id="wm-name" className="input" required value={name} onChange={(e) => setName(e.target.value)} placeholder="New Student Welcome (HI)" />
              </div>
              <div className="field">
                <label htmlFor="wm-aud">Audience</label>
                <select id="wm-aud" className="select" value={audience} onChange={(e) => setAudience(e.target.value as "new" | "returning" | "tag" | "all")}>
                  <option value="new">First-time users</option>
                  <option value="returning">Returning users</option>
                  <option value="tag">Users with specific tag</option>
                  <option value="all">All users</option>
                </select>
              </div>
              <div className="field">
                <label htmlFor="wm-lang">Language</label>
                <select id="wm-lang" className="select" value={language} onChange={(e) => setLanguage(e.target.value as "en" | "hi" | "any")}>
                  <option value="en">English</option>
                  <option value="hi">हिंदी (Hindi)</option>
                  <option value="any">Any language</option>
                </select>
              </div>
            </div>

            {audience === "tag" && (
              <div className="field">
                <label htmlFor="wm-tag">Required tag slug</label>
                <input id="wm-tag" className="input mono" value={tagSlug} onChange={(e) => setTagSlug(e.target.value)} placeholder="upsc-batch-1" />
              </div>
            )}

            <div className="field">
              <label htmlFor="wm-menu">Attach menu (optional)</label>
              <select id="wm-menu" className="select" value={openMenuId} onChange={(e) => setOpenMenuId(e.target.value ? Number(e.target.value) : "")}>
                <option value="">None (use default text only)</option>
                {menus.filter((m) => botId === "" || m.bot_id === botId).map((m) => (
                  <option key={m.id} value={m.id}>{m.name}</option>
                ))}
              </select>
            </div>

            <div className="field">
              <label htmlFor="wm-text">Message text (&#123;first_name&#125;, &#123;username&#125;, &#123;user_id&#125;, &#123;ref&#125;, &#123;course&#125;, &#123;batch&#125;)</label>
              <textarea id="wm-text" className="textarea" required value={text} onChange={(e) => setText(e.target.value)} />
            </div>

            <label className="checkbox-row">
              <input type="checkbox" checked={isDefault} onChange={(e) => setIsDefault(e.target.checked)} />
              Set as default welcome for this audience &amp; language
            </label>

            <div className="row">
              <button type="button" className="btn btn-secondary" onClick={handlePreview}>Preview</button>
              <button type="submit" className="btn btn-primary">Save draft</button>
            </div>
          </form>
        </section>

        <section className="panel stack">
          <h2 className="panel-title">Telegram-like Preview</h2>
          <div className="tg-preview">
            <div className="tg-bubble">{previewText || text || "Click Preview to render placeholders."}</div>
          </div>
          <p className="muted">Preview renders sample student data (अनन्या, @ananya_prep, youtube_2027). Drafts stay inactive until published.</p>
        </section>
      </div>

      <section className="panel">
        <h2 className="panel-title" style={{ marginBottom: 12 }}>Saved welcome messages ({welcomes.length})</h2>
        {welcomes.length === 0 ? (
          <div className="empty-state"><h3>No welcome messages yet</h3><p>Create your first draft above to customize /start.</p></div>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr><th>Name</th><th>Audience / Lang</th><th>Version</th><th>Status</th><th>Actions</th></tr>
              </thead>
              <tbody>
                {welcomes.map((w) => (
                  <tr key={w.id}>
                    <td><strong>{w.name}</strong><div className="muted">{w.text.slice(0, 70)}{w.text.length > 70 ? "…" : ""}</div></td>
                    <td><span className="badge badge-neutral">{w.audience}{w.audience_tag_slug ? `:${w.audience_tag_slug}` : ""}</span> <span className="badge badge-accent">{w.language}</span></td>
                    <td className="mono">v{w.version}</td>
                    <td><span className={`badge ${w.status === "published" ? "badge-ok" : w.status === "draft" ? "badge-warn" : "badge-neutral"}`}>{w.status}</span></td>
                    <td>
                      <div className="row">
                        {w.status !== "published" && <button type="button" className="btn btn-primary btn-sm" onClick={() => setStatus(w, "published")}>Publish</button>}
                        {w.status === "published" && <button type="button" className="btn btn-secondary btn-sm" onClick={() => setStatus(w, "disabled")}>Disable</button>}
                        <button type="button" className="btn btn-danger btn-sm" onClick={() => remove(w)}>Delete</button>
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
