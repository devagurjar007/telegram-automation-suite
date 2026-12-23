"use client";

import React, { useCallback, useEffect, useState } from "react";
import { apiRequest, ApiError } from "@/lib/api";

interface BotSettings {
  display_name: string;
  short_description: string;
  default_language: string;
  welcome_enabled: boolean;
  welcome_text: string;
  support_group_chat_id: number | null;
  forum_topics_enabled: boolean;
  protect_content_default: boolean;
}

interface BotRecord {
  id: number;
  name: string;
  username: string | null;
  role: string;
  settings: BotSettings | null;
}

export default function BotSettingsPage() {
  const [bots, setBots] = useState<BotRecord[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [form, setForm] = useState<BotSettings | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const data = await apiRequest<BotRecord[]>("/bots");
      setBots(data);
      if (data.length > 0 && selectedId === null) {
        setSelectedId(data[0].id);
        setForm(data[0].settings);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load bot settings");
    }
  }, [selectedId]);

  useEffect(() => {
    void load();
  }, [load]);

  const selectBot = (id: number) => {
    setSelectedId(id);
    const found = bots.find((b) => b.id === id);
    setForm(found?.settings || null);
    setNotice(null);
    setError(null);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedId || !form) return;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await apiRequest<BotRecord>(`/bots/${selectedId}/settings`, {
        method: "PUT",
        body: JSON.stringify(form),
      });
      setBots((prev) => prev.map((b) => (b.id === updated.id ? updated : b)));
      setNotice("Bot profile and settings saved.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to save settings");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">Bot Profile &amp; Settings</h1>
          <p className="page-desc">Configure per-bot language, basic welcome text, support supergroup, and content protection defaults.</p>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}
      {notice && <div className="alert alert-ok">{notice}</div>}

      {bots.length === 0 ? (
        <div className="panel empty-state">
          <h3>No bots registered yet</h3>
          <p>Register a bot under Connected Bots first to customize its profile and settings.</p>
        </div>
      ) : (
        <section className="panel">
          <div className="field" style={{ maxWidth: 360, marginBottom: 18 }}>
            <label htmlFor="select-bot">Select bot</label>
            <select
              id="select-bot"
              className="select"
              value={selectedId ?? ""}
              onChange={(e) => selectBot(Number(e.target.value))}
            >
              {bots.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name} ({b.role}) {b.username ? `@${b.username}` : ""}
                </option>
              ))}
            </select>
          </div>

          {form && (
            <form onSubmit={handleSave} className="stack">
              <div className="form-grid cols-2">
                <div className="field">
                  <label htmlFor="bs-name">Display name</label>
                  <input
                    id="bs-name"
                    className="input"
                    value={form.display_name}
                    onChange={(e) => setForm({ ...form, display_name: e.target.value })}
                  />
                </div>
                <div className="field">
                  <label htmlFor="bs-lang">Default language</label>
                  <select
                    id="bs-lang"
                    className="select"
                    value={form.default_language}
                    onChange={(e) => setForm({ ...form, default_language: e.target.value })}
                  >
                    <option value="en">English</option>
                    <option value="hi">हिंदी (Hindi)</option>
                  </select>
                </div>
              </div>

              <div className="field">
                <label htmlFor="bs-desc">Short description</label>
                <input
                  id="bs-desc"
                  className="input"
                  value={form.short_description}
                  onChange={(e) => setForm({ ...form, short_description: e.target.value })}
                  placeholder="Education notes, mock tests, and support"
                />
              </div>

              <div className="field">
                <label htmlFor="bs-welcome">Default /start welcome text (supports &#123;first_name&#125;, &#123;username&#125;, &#123;ref&#125;)</label>
                <textarea
                  id="bs-welcome"
                  className="textarea"
                  value={form.welcome_text}
                  onChange={(e) => setForm({ ...form, welcome_text: e.target.value })}
                />
              </div>

              <div className="field" style={{ maxWidth: 360 }}>
                <label htmlFor="bs-group">Support group chat ID (for M3 Forum Topics)</label>
                <input
                  id="bs-group"
                  type="number"
                  className="input mono"
                  value={form.support_group_chat_id ?? ""}
                  onChange={(e) =>
                    setForm({
                      ...form,
                      support_group_chat_id: e.target.value ? Number(e.target.value) : null,
                    })
                  }
                  placeholder="-1001234567890"
                />
              </div>

              <div className="stack" style={{ gap: 6 }}>
                <label className="checkbox-row">
                  <input
                    type="checkbox"
                    checked={form.welcome_enabled}
                    onChange={(e) => setForm({ ...form, welcome_enabled: e.target.checked })}
                  />
                  Enable welcome message on /start
                </label>
                <label className="checkbox-row">
                  <input
                    type="checkbox"
                    checked={form.forum_topics_enabled}
                    onChange={(e) => setForm({ ...form, forum_topics_enabled: e.target.checked })}
                  />
                  Use Forum Topics mode for support inbox (Milestone 3)
                </label>
                <label className="checkbox-row">
                  <input
                    type="checkbox"
                    checked={form.protect_content_default}
                    onChange={(e) => setForm({ ...form, protect_content_default: e.target.checked })}
                  />
                  Enable Telegram protect_content by default (blocks forwarding, cannot stop screenshots)
                </label>
              </div>

              <div>
                <button type="submit" className="btn btn-primary" disabled={saving}>
                  {saving ? "Saving…" : "Save settings"}
                </button>
              </div>
            </form>
          )}
        </section>
      )}
    </div>
  );
}
