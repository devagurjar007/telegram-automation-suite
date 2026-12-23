"use client";

import React, { useCallback, useEffect, useState } from "react";
import { apiRequest, ApiError } from "@/lib/api";

interface TagItem {
  id: number;
  slug: string;
  name: string;
  color: string;
}

interface UserProfile {
  email: string | null;
  phone: string | null;
  exam_target: string | null;
  batch_label: string | null;
  internal_notes: string;
}

interface TgUser {
  id: number;
  bot_id: number;
  telegram_user_id: number;
  username: string | null;
  first_name: string;
  last_name: string;
  language_code: string | null;
  is_blocked: boolean;
  is_banned: boolean;
  ban_reason: string | null;
  start_param: string | null;
  message_count: number;
  last_seen_at: string;
  tags: TagItem[];
  profile: UserProfile | null;
}

export default function UsersPage() {
  const [users, setUsers] = useState<TgUser[]>([]);
  const [total, setTotal] = useState(0);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [newTagName, setNewTagName] = useState("");
  const [tags, setTags] = useState<TagItem[]>([]);
  const [selected, setSelected] = useState<TgUser | null>(null);
  const [profileForm, setProfileForm] = useState<UserProfile>({
    email: "",
    phone: "",
    exam_target: "",
    batch_label: "",
    internal_notes: "",
  });

  const load = useCallback(async (q = search) => {
    setLoading(true);
    setError(null);
    try {
      const qs = new URLSearchParams({ limit: "50" });
      if (q.trim()) qs.set("search", q.trim());
      const [userPage, allTags] = await Promise.all([
        apiRequest<{ items: TgUser[]; total: number }>(`/users?${qs.toString()}`),
        apiRequest<TagItem[]>("/users/tags/all"),
      ]);
      setUsers(userPage.items);
      setTotal(userPage.total);
      setTags(allTags);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load users");
    } finally {
      setLoading(false);
    }
  }, [search]);

  useEffect(() => {
    void load("");
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const openEditor = (u: TgUser) => {
    setSelected(u);
    setProfileForm({
      email: u.profile?.email || "",
      phone: u.profile?.phone || "",
      exam_target: u.profile?.exam_target || "",
      batch_label: u.profile?.batch_label || "",
      internal_notes: u.profile?.internal_notes || "",
    });
    setNotice(null);
  };

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selected) return;
    try {
      const updated = await apiRequest<TgUser>(`/users/${selected.id}`, {
        method: "PATCH",
        body: JSON.stringify(profileForm),
      });
      setSelected(updated);
      setUsers((prev) => prev.map((x) => (x.id === updated.id ? updated : x)));
      setNotice("Student profile saved.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save profile");
    }
  };

  const handleToggleTagOnUser = async (tagId: number, hasTag: boolean) => {
    if (!selected) return;
    try {
      const updated = await apiRequest<TgUser>(`/users/${selected.id}/tags/${tagId}`, {
        method: hasTag ? "DELETE" : "POST",
      });
      setSelected(updated);
      setUsers((prev) => prev.map((x) => (x.id === updated.id ? updated : x)));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Tag update failed");
    }
  };

  const handleToggleBan = async (u: TgUser) => {
    const nextBan = !u.is_banned;
    const reason = nextBan ? window.prompt("Optional reason for banning this user:", "") || "" : "";
    if (nextBan && !window.confirm(`Ban user ${u.first_name} (${u.telegram_user_id})?`)) return;
    try {
      await apiRequest(`/users/${u.id}/ban`, {
        method: "POST",
        body: JSON.stringify({ banned: nextBan, reason }),
      });
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ban update failed");
    }
  };

  const handleCreateTag = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newTagName.trim()) return;
    try {
      await apiRequest("/users/tags", {
        method: "POST",
        body: JSON.stringify({ name: newTagName.trim(), color: "#0c7bb3" }),
      });
      setNewTagName("");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not create tag");
    }
  };

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">Students / Users ({total})</h1>
          <p className="page-desc">Search by name, @username, or numeric Telegram ID. Edit student profiles, assign tags, and manage bans.</p>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}
      {notice && <div className="alert alert-ok">{notice}</div>}

      <div className="grid-2">
        <form className="panel row" onSubmit={(e) => { e.preventDefault(); void load(search); }}>
          <input
            className="input"
            style={{ flex: 1, minWidth: 180 }}
            placeholder="Search name, username, or Telegram ID…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <button type="submit" className="btn btn-primary btn-sm">Search</button>
        </form>

        <form className="panel row" onSubmit={handleCreateTag}>
          <input
            className="input"
            style={{ flex: 1, minWidth: 160 }}
            placeholder="New tag (e.g. UPSC Morning)"
            value={newTagName}
            onChange={(e) => setNewTagName(e.target.value)}
          />
          <button type="submit" className="btn btn-secondary btn-sm">Add tag</button>
        </form>
      </div>

      {selected && (
        <section className="panel stack">
          <div className="row-between">
            <h2 className="panel-title">
              Student profile: {selected.first_name} {selected.last_name} ({selected.telegram_user_id})
            </h2>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => setSelected(null)}>Close</button>
          </div>
          <div>
            <div className="stat-label" style={{ marginBottom: 6 }}>Assign tags</div>
            <div className="row">
              {tags.length === 0 ? <span className="muted">No tags created yet.</span> : tags.map((t) => {
                const active = selected.tags.some((st) => st.id === t.id);
                return (
                  <button
                    key={t.id}
                    type="button"
                    className={`btn btn-sm ${active ? "btn-primary" : "btn-secondary"}`}
                    onClick={() => handleToggleTagOnUser(t.id, active)}
                  >
                    {active ? "✓ " : "+ "}{t.name}
                  </button>
                );
              })}
            </div>
          </div>
          <form onSubmit={handleSaveProfile} className="stack">
            <div className="form-grid cols-2">
              <div className="field"><label htmlFor="up-exam">Exam target</label><input id="up-exam" className="input" value={profileForm.exam_target || ""} onChange={(e) => setProfileForm({ ...profileForm, exam_target: e.target.value })} /></div>
              <div className="field"><label htmlFor="up-batch">Batch</label><input id="up-batch" className="input" value={profileForm.batch_label || ""} onChange={(e) => setProfileForm({ ...profileForm, batch_label: e.target.value })} /></div>
              <div className="field"><label htmlFor="up-email">Email</label><input id="up-email" className="input" value={profileForm.email || ""} onChange={(e) => setProfileForm({ ...profileForm, email: e.target.value })} /></div>
              <div className="field"><label htmlFor="up-phone">Phone</label><input id="up-phone" className="input" value={profileForm.phone || ""} onChange={(e) => setProfileForm({ ...profileForm, phone: e.target.value })} /></div>
            </div>
            <div className="field"><label htmlFor="up-notes">Internal notes (never shown to student)</label><textarea id="up-notes" className="textarea" value={profileForm.internal_notes} onChange={(e) => setProfileForm({ ...profileForm, internal_notes: e.target.value })} /></div>
            <div><button type="submit" className="btn btn-primary btn-sm">Save profile</button></div>
          </form>
        </section>
      )}

      <section className="panel">
        {loading ? (
          <p className="muted">Loading users…</p>
        ) : users.length === 0 ? (
          <div className="empty-state">
            <h3>No users found</h3>
            <p>Students will appear here automatically once they press /start in a connected working bot.</p>
          </div>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Student</th>
                  <th>Telegram ID</th>
                  <th>Tags</th>
                  <th>Msgs</th>
                  <th>Status</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {users.map((u) => (
                  <tr key={u.id}>
                    <td>
                      <div style={{ fontWeight: 600 }}>{u.first_name} {u.last_name}</div>
                      <div className="muted">{u.username ? `@${u.username}` : "—"} · {u.language_code || "?"}</div>
                    </td>
                    <td className="mono">{u.telegram_user_id}</td>
                    <td><div className="row">{u.tags.map((t) => <span key={t.id} className="badge badge-accent">{t.name}</span>)}</div></td>
                    <td>{u.message_count}</td>
                    <td>
                      {u.is_banned ? <span className="badge badge-danger">Banned</span> : u.is_blocked ? <span className="badge badge-warn">Blocked</span> : <span className="badge badge-ok">Active</span>}
                    </td>
                    <td>
                      <div className="row">
                        <button type="button" className="btn btn-secondary btn-sm" onClick={() => openEditor(u)}>Profile</button>
                        <button type="button" className={`btn btn-sm ${u.is_banned ? "btn-secondary" : "btn-danger"}`} onClick={() => handleToggleBan(u)}>
                          {u.is_banned ? "Unban" : "Ban"}
                        </button>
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
