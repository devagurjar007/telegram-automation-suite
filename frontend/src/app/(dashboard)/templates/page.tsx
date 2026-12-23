"use client";

import React, { useCallback, useEffect, useState } from "react";
import { apiRequest, ApiError } from "@/lib/api";

interface TemplateItem {
  id: number;
  slug: string;
  name: string;
  category: string;
  language: string;
  text: string;
  is_enabled: boolean;
}

export default function TemplatesPage() {
  const [items, setItems] = useState<TemplateItem[]>([]);
  const [name, setName] = useState("");
  const [category, setCategory] = useState("support");
  const [language, setLanguage] = useState<"en" | "hi" | "any">("en");
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setItems(await apiRequest<TemplateItem[]>("/templates"));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load templates");
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null); setNotice(null);
    try {
      await apiRequest("/templates", {
        method: "POST",
        body: JSON.stringify({ name, category, language, text }),
      });
      setName(""); setText("");
      setNotice("Template saved.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save template");
    }
  };

  const remove = async (id: number) => {
    if (!window.confirm("Delete this template?")) return;
    await apiRequest(`/templates/${id}`, { method: "DELETE" });
    await load();
  };

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">Templates &amp; Quick Replies</h1>
          <p className="page-desc">Reusable replies with placeholders ready for Support Inbox (M3) and Broadcasts (M6).</p>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}
      {notice && <div className="alert alert-ok">{notice}</div>}

      <section className="panel">
        <h2 className="panel-title" style={{ marginBottom: 12 }}>New template</h2>
        <form onSubmit={handleCreate} className="stack">
          <div className="form-grid cols-2">
            <div className="field">
              <label htmlFor="tp-name">Template name</label>
              <input id="tp-name" className="input" required value={name} onChange={(e) => setName(e.target.value)} placeholder="Fee Receipt Confirmation" />
            </div>
            <div className="field">
              <label htmlFor="tp-cat">Category</label>
              <input id="tp-cat" className="input" value={category} onChange={(e) => setCategory(e.target.value)} />
            </div>
            <div className="field">
              <label htmlFor="tp-lang">Language</label>
              <select id="tp-lang" className="select" value={language} onChange={(e) => setLanguage(e.target.value as "en" | "hi" | "any")}>
                <option value="en">English</option>
                <option value="hi">हिंदी (Hindi)</option>
                <option value="any">Any</option>
              </select>
            </div>
          </div>
          <div className="field">
            <label htmlFor="tp-text">Template body</label>
            <textarea id="tp-text" className="textarea" required value={text} onChange={(e) => setText(e.target.value)} placeholder="Hi {first_name}, ..." />
          </div>
          <div><button type="submit" className="btn btn-primary">Save template</button></div>
        </form>
      </section>

      <section className="panel">
        <h2 className="panel-title" style={{ marginBottom: 12 }}>Saved templates ({items.length})</h2>
        {items.length === 0 ? (
          <div className="empty-state"><h3>No templates yet</h3><p>Save common replies here to reuse across support and announcements.</p></div>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Name</th><th>Category / Lang</th><th>Preview</th><th>Action</th></tr></thead>
              <tbody>
                {items.map((t) => (
                  <tr key={t.id}>
                    <td><strong>{t.name}</strong><div className="muted mono">{t.slug}</div></td>
                    <td><span className="badge badge-neutral">{t.category}</span> <span className="badge badge-accent">{t.language}</span></td>
                    <td>{t.text.slice(0, 90)}{t.text.length > 90 ? "…" : ""}</td>
                    <td><button type="button" className="btn btn-danger btn-sm" onClick={() => remove(t.id)}>Delete</button></td>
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
