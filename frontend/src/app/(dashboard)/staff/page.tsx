"use client";

import React, { useCallback, useEffect, useState } from "react";
import { apiRequest, ApiError } from "@/lib/api";
import { StaffUser, useApp } from "@/lib/theme";

interface RoleItem {
  id: number;
  slug: string;
  name: string;
  description: string;
  permissions: string[];
}

export default function StaffPage() {
  const { user } = useApp();
  const [staff, setStaff] = useState<StaffUser[]>([]);
  const [roles, setRoles] = useState<RoleItem[]>([]);
  const [email, setEmail] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [password, setPassword] = useState("");
  const [roleSlug, setRoleSlug] = useState("support_agent");
  const [tgId, setTgId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!user?.is_owner) return;
    try {
      const [s, r] = await Promise.all([
        apiRequest<StaffUser[]>("/staff"),
        apiRequest<RoleItem[]>("/staff/roles"),
      ]);
      setStaff(s);
      setRoles(r);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load staff");
    }
  }, [user]);

  useEffect(() => {
    void load();
  }, [load]);

  if (!user?.is_owner) {
    return (
      <div className="panel alert alert-error">
        Owner-only access required. Staff accounts cannot view or modify roles.
      </div>
    );
  }

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    try {
      await apiRequest("/staff", {
        method: "POST",
        body: JSON.stringify({
          email,
          display_name: displayName,
          password,
          role_slug: roleSlug,
          telegram_user_id: tgId.trim() ? Number(tgId) : null,
        }),
      });
      setEmail("");
      setDisplayName("");
      setPassword("");
      setTgId("");
      setNotice("Staff account created with server-enforced role permissions.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not create staff");
    }
  };

  const handleToggleActive = async (m: StaffUser) => {
    try {
      await apiRequest(`/staff/${m.id}`, {
        method: "PATCH",
        body: JSON.stringify({ is_active: !m.is_active }),
      });
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Update failed");
    }
  };

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">Staff, Roles &amp; Permissions</h1>
          <p className="page-desc">
            Only the primary owner can grant limited roles. Staff can never access bot tokens, secrets, backups, or owner settings.
          </p>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}
      {notice && <div className="alert alert-ok">{notice}</div>}

      <section className="panel">
        <h2 className="panel-title" style={{ marginBottom: 14 }}>Invite limited staff member</h2>
        <form onSubmit={handleCreate} className="stack">
          <div className="form-grid cols-2">
            <div className="field">
              <label htmlFor="st-name">Display name</label>
              <input id="st-name" className="input" required value={displayName} onChange={(e) => setDisplayName(e.target.value)} />
            </div>
            <div className="field">
              <label htmlFor="st-email">Email</label>
              <input id="st-email" type="email" className="input" required value={email} onChange={(e) => setEmail(e.target.value)} />
            </div>
            <div className="field">
              <label htmlFor="st-pw">Temporary password (min 10 chars)</label>
              <input id="st-pw" type="password" className="input" required minLength={10} value={password} onChange={(e) => setPassword(e.target.value)} />
            </div>
            <div className="field">
              <label htmlFor="st-role">Role</label>
              <select id="st-role" className="select" value={roleSlug} onChange={(e) => setRoleSlug(e.target.value)}>
                {roles.filter((r) => r.slug !== "owner").map((r) => (
                  <option key={r.slug} value={r.slug}>{r.name}</option>
                ))}
              </select>
            </div>
            <div className="field">
              <label htmlFor="st-tg">Numeric Telegram ID (optional)</label>
              <input id="st-tg" type="number" className="input mono" value={tgId} onChange={(e) => setTgId(e.target.value)} />
            </div>
          </div>
          <div>
            <button type="submit" className="btn btn-primary">Add staff member</button>
          </div>
        </form>
      </section>

      <section className="panel">
        <h2 className="panel-title" style={{ marginBottom: 14 }}>Active accounts ({staff.length})</h2>
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Account</th>
                <th>Role</th>
                <th>2FA</th>
                <th>Status</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {staff.map((m) => (
                <tr key={m.id}>
                  <td>
                    <div style={{ fontWeight: 600 }}>{m.display_name}</div>
                    <div className="muted">{m.email}</div>
                  </td>
                  <td>
                    <span className={`badge ${m.is_owner ? "badge-accent" : "badge-neutral"}`}>
                      {m.role_name}
                    </span>
                  </td>
                  <td>{m.totp_enabled ? <span className="badge badge-ok">On</span> : <span className="badge badge-neutral">Off</span>}</td>
                  <td>{m.is_active ? <span className="badge badge-ok">Active</span> : <span className="badge badge-danger">Disabled</span>}</td>
                  <td>
                    {!m.is_owner ? (
                      <button type="button" className="btn btn-secondary btn-sm" onClick={() => handleToggleActive(m)}>
                        {m.is_active ? "Disable" : "Enable"}
                      </button>
                    ) : (
                      <span className="muted">Immutable owner</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
