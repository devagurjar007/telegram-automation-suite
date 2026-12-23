"use client";

import React, { useCallback, useEffect, useState } from "react";
import { apiRequest, ApiError } from "@/lib/api";

interface RegItem {
  id: number;
  form_id: number;
  form_title: string;
  telegram_user_id: number;
  status: string;
  consent_accepted: boolean;
  reviewer_notes: string;
  answers: Record<string, string>;
  submitted_at: string | null;
}

export default function StudentRegistrationPage() {
  const [items, setItems] = useState<RegItem[]>([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async (st = statusFilter) => {
    setError(null);
    try {
      const qs = st ? `?status=${encodeURIComponent(st)}` : "";
      setItems(await apiRequest<RegItem[]>(`/registrations${qs}`));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load registrations");
    }
  }, [statusFilter]);

  useEffect(() => { void load(""); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const review = async (id: number, status: "approved" | "rejected") => {
    const notes = window.prompt(`Optional reviewer notes for ${status}:`, "") || "";
    try {
      await apiRequest(`/submissions/${id}/review`, {
        method: "PATCH",
        body: JSON.stringify({ status, reviewer_notes: notes }),
      });
      setNotice(`Submission #${id} marked ${status}.`);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Review failed");
    }
  };

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">Student Registration ({items.length})</h1>
          <p className="page-desc">Review submitted forms, approve/reject students (auto-assigns configured batch tag on approval).</p>
        </div>
        <div className="row">
          <select className="select" style={{ minHeight: 38 }} value={statusFilter} onChange={(e) => { setStatusFilter(e.target.value); void load(e.target.value); }}>
            <option value="">All statuses</option>
            <option value="submitted">Pending review</option>
            <option value="approved">Approved</option>
            <option value="rejected">Rejected</option>
          </select>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}
      {notice && <div className="alert alert-ok">{notice}</div>}

      <section className="panel">
        {items.length === 0 ? (
          <div className="empty-state"><h3>No submissions yet</h3><p>Create a form in Form Builder and share /form &lt;slug&gt; with students.</p></div>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Form / User</th><th>Answers</th><th>Status</th><th>Action</th></tr></thead>
              <tbody>
                {items.map((r) => (
                  <tr key={r.id}>
                    <td><strong>{r.form_title}</strong><div className="muted mono">TG: {r.telegram_user_id}</div></td>
                    <td className="mono muted">{JSON.stringify(r.answers)}</td>
                    <td><span className={`badge ${r.status === "approved" ? "badge-ok" : r.status === "rejected" ? "badge-danger" : "badge-warn"}`}>{r.status}</span></td>
                    <td>
                      <div className="row">
                        <button type="button" className="btn btn-primary btn-sm" onClick={() => review(r.id, "approved")}>Approve</button>
                        <button type="button" className="btn btn-danger btn-sm" onClick={() => review(r.id, "rejected")}>Reject</button>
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
