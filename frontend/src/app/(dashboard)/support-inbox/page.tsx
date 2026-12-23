"use client";

import React, { useCallback, useEffect, useState } from "react";
import { apiRequest, ApiError } from "@/lib/api";
import { useApp } from "@/lib/theme";

interface TicketSummary {
  id: number;
  telegram_user_id: number;
  user_display_name: string;
  username: string | null;
  status: string;
  priority: string;
  subject: string;
  assigned_staff_id: number | null;
  forum_topic_id: number | null;
  last_message_preview: string;
  unread_count: number;
}
interface MsgRow { id: number; direction: string; text: string; message_type: string; created_at: string; }
interface NoteRow { id: number; author_label: string; body: string; created_at: string; }
interface TicketDetail {
  ticket: TicketSummary;
  messages: MsgRow[];
  internal_notes: NoteRow[];
  user_tags: string[];
  user_is_banned: boolean;
}
interface TemplateOpt { id: number; name: string; text: string; }

export default function SupportInboxPage() {
  const { user } = useApp();
  const [tickets, setTickets] = useState<TicketSummary[]>([]);
  const [templates, setTemplates] = useState<TemplateOpt[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [detail, setDetail] = useState<TicketDetail | null>(null);
  const [statusFilter, setStatusFilter] = useState("");
  const [replyText, setReplyText] = useState("");
  const [noteText, setNoteText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadList = useCallback(async (st = statusFilter) => {
    try {
      const qs = st ? `?status=${encodeURIComponent(st)}` : "";
      const [t, tpl] = await Promise.all([
        apiRequest<TicketSummary[]>(`/inbox/tickets${qs}`),
        apiRequest<TemplateOpt[]>("/templates"),
      ]);
      setTickets(t);
      setTemplates(tpl);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load support inbox");
    }
  }, [statusFilter]);

  const loadDetail = useCallback(async (id: number) => {
    setSelectedId(id);
    setError(null);
    try {
      setDetail(await apiRequest<TicketDetail>(`/inbox/tickets/${id}`));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Cannot open ticket");
    }
  }, []);

  useEffect(() => { void loadList(""); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const sendReply = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedId || !replyText.trim()) return;
    setError(null);
    try {
      await apiRequest(`/inbox/tickets/${selectedId}/reply`, {
        method: "POST",
        body: JSON.stringify({ text: replyText }),
      });
      setReplyText("");
      setNotice("Reply recorded (and delivered when live bot messenger is active).");
      await loadDetail(selectedId);
      await loadList();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Reply failed");
    }
  };

  const addNote = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedId || !noteText.trim()) return;
    await apiRequest(`/inbox/tickets/${selectedId}/notes`, {
      method: "POST",
      body: JSON.stringify({ body: noteText }),
    });
    setNoteText("");
    await loadDetail(selectedId);
  };

  const changeStatus = async (nextStatus: string) => {
    if (!selectedId) return;
    await apiRequest(`/inbox/tickets/${selectedId}`, {
      method: "PATCH",
      body: JSON.stringify({ status: nextStatus }),
    });
    await loadDetail(selectedId);
    await loadList();
  };

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">Support Inbox</h1>
          <p className="page-desc">
            {user?.is_owner
              ? "Forum Topics 1:1 mirroring, internal notes, ticket states, and canned replies."
              : "Showing tickets assigned to you (enforced server-side)."}
          </p>
        </div>
        <select className="select" style={{ minHeight: 38 }} value={statusFilter} onChange={(e) => { setStatusFilter(e.target.value); void loadList(e.target.value); }}>
          <option value="">All states</option>
          <option value="open">Open</option>
          <option value="pending">Pending</option>
          <option value="resolved">Resolved</option>
          <option value="closed">Closed</option>
          <option value="spam">Spam</option>
        </select>
      </div>

      {error && <div className="alert alert-error">{error}</div>}
      {notice && <div className="alert alert-ok">{notice}</div>}

      <div className="grid-2">
        <section className="panel stack">
          <h2 className="panel-title">Conversations ({tickets.length})</h2>
          {tickets.length === 0 ? (
            <div className="empty-state"><h3>Inbox is empty</h3><p>Student messages and /support requests will appear here automatically.</p></div>
          ) : (
            <div className="stack" style={{ gap: 8 }}>
              {tickets.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  className="panel"
                  style={{
                    textAlign: "left",
                    cursor: "pointer",
                    borderColor: selectedId === t.id ? "var(--accent)" : "var(--border-subtle)",
                    padding: 12,
                  }}
                  onClick={() => loadDetail(t.id)}
                >
                  <div className="row-between">
                    <strong>{t.user_display_name}</strong>
                    <span className={`badge ${t.status === "open" ? "badge-accent" : t.status === "resolved" ? "badge-ok" : "badge-neutral"}`}>{t.status}</span>
                  </div>
                  <div className="muted" style={{ marginTop: 4 }}>{t.last_message_preview || "No messages"}</div>
                  <div className="muted mono" style={{ marginTop: 4 }}>
                    TG: {t.telegram_user_id} {t.forum_topic_id ? `· Topic #${t.forum_topic_id}` : ""}
                  </div>
                </button>
              ))}
            </div>
          )}
        </section>

        <section className="panel stack">
          {!detail ? (
            <div className="empty-state"><h3>Select a conversation</h3><p>Pick a ticket on the left to reply, add private notes, or update state.</p></div>
          ) : (
            <>
              <div className="row-between">
                <div>
                  <h2 className="panel-title">{detail.ticket.user_display_name}</h2>
                  <div className="muted mono">
                    {detail.ticket.username ? `@${detail.ticket.username} · ` : ""}{detail.ticket.telegram_user_id}
                  </div>
                </div>
                <select className="select" style={{ minHeight: 36, width: 130 }} value={detail.ticket.status} onChange={(e) => changeStatus(e.target.value)}>
                  <option value="open">Open</option>
                  <option value="pending">Pending</option>
                  <option value="resolved">Resolved</option>
                  <option value="closed">Closed</option>
                  <option value="spam">Spam</option>
                </select>
              </div>

              {detail.user_tags.length > 0 && (
                <div className="row">{detail.user_tags.map((tg) => <span key={tg} className="badge badge-accent">{tg}</span>)}</div>
              )}

              <div className="stack" style={{ maxHeight: 280, overflowY: "auto", gap: 8 }}>
                {detail.messages.map((m) => (
                  <div
                    key={m.id}
                    className="panel"
                    style={{
                      padding: 10,
                      background: m.direction === "outbound" ? "var(--accent-soft)" : "var(--bg-surface-muted)",
                    }}
                  >
                    <div className="muted" style={{ fontSize: 11 }}>{m.direction === "outbound" ? "Staff reply" : "Student"}</div>
                    <div>{m.text}</div>
                  </div>
                ))}
              </div>

              <form onSubmit={sendReply} className="stack">
                {templates.length > 0 && (
                  <select className="select" style={{ minHeight: 36 }} defaultValue="" onChange={(e) => {
                    const tpl = templates.find((x) => x.id === Number(e.target.value));
                    if (tpl) setReplyText(tpl.text);
                  }}>
                    <option value="">Insert canned reply template…</option>
                    {templates.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
                  </select>
                )}
                <textarea className="textarea" placeholder="Write reply to student…" value={replyText} onChange={(e) => setReplyText(e.target.value)} />
                <button type="submit" className="btn btn-primary btn-sm">Send reply</button>
              </form>

              <div style={{ borderTop: "1px solid var(--border-subtle)", paddingTop: 12 }} className="stack">
                <h3 className="panel-title">Internal notes (never sent to user)</h3>
                {detail.internal_notes.map((n) => (
                  <div key={n.id} className="alert alert-info"><strong>{n.author_label}:</strong> {n.body}</div>
                ))}
                <form onSubmit={addNote} className="row">
                  <input className="input" style={{ flex: 1 }} placeholder="Add private staff note…" value={noteText} onChange={(e) => setNoteText(e.target.value)} />
                  <button type="submit" className="btn btn-secondary btn-sm">Add note</button>
                </form>
              </div>
            </>
          )}
        </section>
      </div>
    </div>
  );
}
