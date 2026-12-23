"use client";

import React, { useEffect, useState } from "react";
import { apiRequest, ApiError } from "@/lib/api";

interface AnalyticsData {
  timezone: string;
  generated_at_local: string;
  observable_only: boolean;
  bot: { users_total: number; users_active_7d: number; users_blocked: number; menu_clicks: number; auto_replies: number; form_submissions: number; };
  education: { courses_total: number; courses_published: number; enrolments_total: number; tests_total: number; attempts_total: number; avg_score_pct: number; };
  stars: { currency: string; orders_total: number; orders_paid: number; gross_stars: number; refunded_stars: number; net_stars: number; };
  support: Record<string, number>;
  communication: { broadcasts_total: number; messages_sent: number; users_blocked_during_send: number; messages_failed: number; moderation_events: number; };
  automation: { workflows_total: number; workflows_enabled: number; workflow_executions: number; referrals_total: number; coupon_redemptions: number; };
}

export default function AnalyticsPage() {
  const [data, setData] = useState<AnalyticsData | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiRequest<AnalyticsData>("/analytics/overview")
      .then(setData)
      .catch((err) => setError(err instanceof ApiError ? err.message : "Failed to load analytics"));
  }, []);

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">Analytics & Reports</h1>
          <p className="page-desc">
            Unified observable metrics only (no fake open/read rates).
            {data ? ` Timezone: ${data.timezone}` : ""}
          </p>
        </div>
      </div>
      {error && <div className="alert alert-error">{error}</div>}
      {!data ? (
        <div className="panel muted">Loading observable analytics…</div>
      ) : (
        <>
          <section className="panel">
            <h3 style={{ marginBottom: 12 }}>Bot & Audience</h3>
            <div className="stats-grid">
              <div className="stat-card"><span className="muted">Total Users</span><strong>{data.bot.users_total}</strong></div>
              <div className="stat-card"><span className="muted">Active (7d)</span><strong>{data.bot.users_active_7d}</strong></div>
              <div className="stat-card"><span className="muted">Blocked Bot</span><strong>{data.bot.users_blocked}</strong></div>
              <div className="stat-card"><span className="muted">Menu Clicks</span><strong>{data.bot.menu_clicks}</strong></div>
              <div className="stat-card"><span className="muted">Auto-Replies</span><strong>{data.bot.auto_replies}</strong></div>
              <div className="stat-card"><span className="muted">Form Submissions</span><strong>{data.bot.form_submissions}</strong></div>
            </div>
          </section>

          <section className="panel">
            <h3 style={{ marginBottom: 12 }}>Education & Quizzes</h3>
            <div className="stats-grid">
              <div className="stat-card"><span className="muted">Published Courses</span><strong>{data.education.courses_published} / {data.education.courses_total}</strong></div>
              <div className="stat-card"><span className="muted">Enrolments</span><strong>{data.education.enrolments_total}</strong></div>
              <div className="stat-card"><span className="muted">Tests</span><strong>{data.education.tests_total}</strong></div>
              <div className="stat-card"><span className="muted">Attempts</span><strong>{data.education.attempts_total}</strong></div>
              <div className="stat-card"><span className="muted">Avg Score</span><strong>{data.education.avg_score_pct}%</strong></div>
            </div>
          </section>

          <section className="panel">
            <h3 style={{ marginBottom: 12 }}>Telegram Stars ({data.stars.currency}) Revenue</h3>
            <div className="stats-grid">
              <div className="stat-card"><span className="muted">Paid Orders</span><strong>{data.stars.orders_paid} / {data.stars.orders_total}</strong></div>
              <div className="stat-card"><span className="muted">Gross Stars</span><strong>{data.stars.gross_stars} XTR</strong></div>
              <div className="stat-card"><span className="muted">Refunded Stars</span><strong>{data.stars.refunded_stars} XTR</strong></div>
              <div className="stat-card"><span className="muted">Net Stars</span><strong>{data.stars.net_stars} XTR</strong></div>
            </div>
          </section>

          <section className="panel">
            <h3 style={{ marginBottom: 12 }}>Support, Broadcasts & Automation</h3>
            <div className="stats-grid">
              <div className="stat-card"><span className="muted">Open Tickets</span><strong>{data.support.open ?? 0}</strong></div>
              <div className="stat-card"><span className="muted">Resolved Tickets</span><strong>{data.support.resolved ?? 0}</strong></div>
              <div className="stat-card"><span className="muted">Broadcast Sent</span><strong>{data.communication.messages_sent}</strong></div>
              <div className="stat-card"><span className="muted">Moderation Events</span><strong>{data.communication.moderation_events}</strong></div>
              <div className="stat-card"><span className="muted">Workflow Runs</span><strong>{data.automation.workflow_executions}</strong></div>
              <div className="stat-card"><span className="muted">Referrals / Coupons</span><strong>{data.automation.referrals_total} / {data.automation.coupon_redemptions}</strong></div>
            </div>
          </section>
        </>
      )}
    </div>
  );
}
