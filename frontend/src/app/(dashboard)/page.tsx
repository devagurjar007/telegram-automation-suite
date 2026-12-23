"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { apiRequest, ApiError } from "@/lib/api";
import { useApp } from "@/lib/theme";

interface ActivityLog {
  id: number;
  actor_label: string;
  action: string;
  target_type: string;
  target_id: string;
  created_at: string;
}

interface OverviewStats {
  total_bots: number;
  active_bots: number;
  total_users: number;
  active_users_7d: number;
  new_users_today: number;
  blocked_users: number;
  banned_users: number;
  updates_received_24h: number;
  updates_failed_24h: number;
  recent_activity: ActivityLog[];
  timezone: string;
  notes: string[];
}

interface BasicAnalytics {
  daily_new_users: { date: string; count: number }[];
  top_menu_buttons: { id: number; label: string; clicks: number; menu_name: string }[];
  top_auto_replies: { id: number; name: string; hits: number }[];
  top_start_params: { start_param: string; users: number }[];
}

export default function OverviewPage() {
  const { lang, user } = useApp();
  const [stats, setStats] = useState<OverviewStats | null>(null);
  const [analytics, setAnalytics] = useState<BasicAnalytics | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ov, an] = await Promise.all([
        apiRequest<OverviewStats>("/overview"),
        apiRequest<BasicAnalytics>("/analytics/basic"),
      ]);
      setStats(ov);
      setAnalytics(an);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load overview");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const maxDaily = Math.max(1, ...(analytics?.daily_new_users.map((d) => d.count) || [1]));

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">{lang === "hi" ? "ओवरव्यू" : "Overview"}</h1>
          <p className="page-desc">
            {lang === "hi"
              ? "केवल वास्तविक डेटाबेस और टेलीग्राम बॉट स्थिति।"
              : "Real persisted metrics only — zero estimated or fabricated Telegram counts."}
          </p>
        </div>
        <div className="row">
          <button type="button" className="btn btn-secondary btn-sm" onClick={load} disabled={loading}>
            {loading ? "Loading…" : lang === "hi" ? "रिफ़्रेश" : "Refresh"}
          </button>
          {user?.is_owner && (
            <Link href="/bots" className="btn btn-primary btn-sm">
              {lang === "hi" ? "बॉट्स प्रबंधित करें" : "Manage bots"}
            </Link>
          )}
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      <div className="stats-grid">
        <div className="stat-card">
          <div className="stat-label">{lang === "hi" ? "कनेक्टेड बॉट्स" : "Connected bots"}</div>
          <div className="stat-value">{stats ? `${stats.active_bots}/${stats.total_bots}` : "—"}</div>
          <div className="stat-meta">{lang === "hi" ? "सक्रिय / कुल" : "Active / total"}</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">{lang === "hi" ? "कुल यूज़र्स" : "Total users"}</div>
          <div className="stat-value">{stats ? stats.total_users : "—"}</div>
          <div className="stat-meta">{stats ? `${stats.new_users_today} new today (${stats.timezone})` : "—"}</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">{lang === "hi" ? "सक्रिय (7 दिन)" : "Active (7 days)"}</div>
          <div className="stat-value">{stats ? stats.active_users_7d : "—"}</div>
          <div className="stat-meta">{stats ? `${stats.blocked_users} blocked · ${stats.banned_users} banned` : "—"}</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">{lang === "hi" ? "अपडेट्स (24 घंटे)" : "Updates (24h)"}</div>
          <div className="stat-value">{stats ? stats.updates_received_24h : "—"}</div>
          <div className="stat-meta">{stats ? `${stats.updates_failed_24h} failed` : "—"}</div>
        </div>
      </div>

      {analytics && (
        <div className="grid-2">
          <section className="panel">
            <h2 className="panel-title">New users (last 7 days)</h2>
            <div className="bar-row" aria-label="Daily new users bar chart">
              {analytics.daily_new_users.map((d) => (
                <div key={d.date} className="bar-col">
                  <span className="muted" style={{ fontSize: 11 }}>{d.count}</span>
                  <div
                    className="bar-fill"
                    style={{ height: `${Math.max(5, Math.round((d.count / maxDaily) * 76))}px` }}
                  />
                  <span className="bar-lbl">{d.date.slice(5)}</span>
                </div>
              ))}
            </div>
          </section>

          <section className="panel stack">
            <h2 className="panel-title">Top Engagement (Observable)</h2>
            <div className="row" style={{ gap: 8 }}>
              {analytics.top_menu_buttons.slice(0, 4).map((b) => (
                <span key={b.id} className="badge badge-accent">{b.label}: {b.clicks} clicks</span>
              ))}
              {analytics.top_auto_replies.slice(0, 4).map((r) => (
                <span key={r.id} className="badge badge-ok">{r.name}: {r.hits} hits</span>
              ))}
              {analytics.top_start_params.slice(0, 4).map((s) => (
                <span key={s.start_param} className="badge badge-neutral">ref:{s.start_param} ({s.users})</span>
              ))}
              {analytics.top_menu_buttons.length === 0 &&
                analytics.top_auto_replies.length === 0 &&
                analytics.top_start_params.length === 0 && (
                  <span className="muted">Clicks, auto-reply hits, and referral start params will populate here as students interact with your bot.</span>
                )}
            </div>
          </section>
        </div>
      )}

      <div className="grid-2">
        <section className="panel">
          <div className="panel-header">
            <h2 className="panel-title">{lang === "hi" ? "हालिया गतिविधि" : "Recent activity"}</h2>
            <Link href="/activity-logs" className="btn btn-secondary btn-sm">{lang === "hi" ? "सभी देखें" : "View all"}</Link>
          </div>
          {!stats || stats.recent_activity.length === 0 ? (
            <div className="empty-state">
              <h3>No activity yet</h3>
              <p>Connect your Owner Control Bot or Working Bot to start receiving updates.</p>
            </div>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>Action</th><th>Actor</th><th>Time</th></tr></thead>
                <tbody>
                  {stats.recent_activity.map((item) => (
                    <tr key={item.id}>
                      <td className="mono">{item.action}</td>
                      <td>{item.actor_label}</td>
                      <td className="muted">
                        {new Date(item.created_at).toLocaleString("en-IN", {
                          timeZone: stats.timezone,
                          dateStyle: "short",
                          timeStyle: "short",
                        })}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section className="panel">
          <div className="panel-header">
            <h2 className="panel-title">{lang === "hi" ? "त्वरित लिंक" : "Core Bot Shortcuts"}</h2>
            <Link href="/diagnostics" className="btn btn-secondary btn-sm">Diagnostics</Link>
          </div>
          <div className="row">
            <Link href="/welcome-messages" className="btn btn-secondary btn-sm">Welcome Editor</Link>
            <Link href="/menu-builder" className="btn btn-secondary btn-sm">Menu Builder</Link>
            <Link href="/auto-replies" className="btn btn-secondary btn-sm">Auto-Replies</Link>
            <Link href="/templates" className="btn btn-secondary btn-sm">Templates</Link>
            <Link href="/segments" className="btn btn-secondary btn-sm">Tags &amp; Segments</Link>
          </div>
        </section>
      </div>
    </div>
  );
}
