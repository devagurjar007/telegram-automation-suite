"use client";

import React, { useCallback, useEffect, useState } from "react";
import { apiRequest, ApiError } from "@/lib/api";

interface TagItem { id: number; slug: string; name: string; color: string; }
interface SegmentItem {
  id: number;
  slug: string;
  name: string;
  description: string;
  filters: Record<string, unknown>;
  matching_users: number;
}

export default function SegmentsPage() {
  const [tags, setTags] = useState<TagItem[]>([]);
  const [segments, setSegments] = useState<SegmentItem[]>([]);
  const [tagName, setTagName] = useState("");
  const [segName, setSegName] = useState("");
  const [segDesc, setSegDesc] = useState("");
  const [langFilter, setLangFilter] = useState<"any" | "en" | "hi">("any");
  const [activeDays, setActiveDays] = useState("");
  const [startPrefix, setStartPrefix] = useState("");
  const [previewCount, setPreviewCount] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [t, s] = await Promise.all([
        apiRequest<TagItem[]>("/users/tags/all"),
        apiRequest<SegmentItem[]>("/segments"),
      ]);
      setTags(t);
      setSegments(s);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load tags and segments");
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const buildFilters = () => ({
    language: langFilter,
    exclude_blocked: true,
    exclude_banned: true,
    active_within_days: activeDays.trim() ? Number(activeDays) : null,
    start_param_prefix: startPrefix.trim() || null,
  });

  const handlePreview = async () => {
    const res = await apiRequest<{ matching_users: number }>("/segments/preview", {
      method: "POST",
      body: JSON.stringify(buildFilters()),
    });
    setPreviewCount(res.matching_users);
  };

  const handleCreateTag = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!tagName.trim()) return;
    setError(null);
    try {
      await apiRequest("/users/tags", {
        method: "POST",
        body: JSON.stringify({ name: tagName.trim(), color: "#0c7bb3" }),
      });
      setTagName("");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Tag creation failed");
    }
  };

  const handleCreateSegment = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null); setNotice(null);
    try {
      await apiRequest("/segments", {
        method: "POST",
        body: JSON.stringify({ name: segName, description: segDesc, filters: buildFilters() }),
      });
      setSegName(""); setSegDesc(""); setPreviewCount(null);
      setNotice("Segment saved.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save segment");
    }
  };

  const deleteSeg = async (id: number) => {
    if (!window.confirm("Delete this segment?")) return;
    await apiRequest(`/segments/${id}`, { method: "DELETE" });
    await load();
  };

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">Tags &amp; Dynamic Segments</h1>
          <p className="page-desc">Organize students for targeted welcomes, auto-replies, and future broadcasts (M6).</p>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}
      {notice && <div className="alert alert-ok">{notice}</div>}

      <div className="grid-2">
        <section className="panel stack">
          <h2 className="panel-title">User tags ({tags.length})</h2>
          <form onSubmit={handleCreateTag} className="row">
            <input className="input" style={{ flex: 1 }} placeholder="New tag name…" value={tagName} onChange={(e) => setTagName(e.target.value)} />
            <button type="submit" className="btn btn-primary btn-sm">Add</button>
          </form>
          <div className="row">
            {tags.map((t) => <span key={t.id} className="badge badge-accent">{t.name}</span>)}
          </div>
        </section>

        <section className="panel stack">
          <h2 className="panel-title">Create audience segment</h2>
          <form onSubmit={handleCreateSegment} className="stack">
            <input className="input" required placeholder="Segment name (e.g. Active Hindi Students)" value={segName} onChange={(e) => setSegName(e.target.value)} />
            <input className="input" placeholder="Description" value={segDesc} onChange={(e) => setSegDesc(e.target.value)} />
            <div className="form-grid cols-2">
              <select className="select" value={langFilter} onChange={(e) => setLangFilter(e.target.value as typeof langFilter)}>
                <option value="any">Language: Any</option>
                <option value="en">English</option>
                <option value="hi">Hindi (hi)</option>
              </select>
              <input className="input" type="number" min={1} placeholder="Active within N days" value={activeDays} onChange={(e) => setActiveDays(e.target.value)} />
            </div>
            <input className="input mono" placeholder="Start param prefix (e.g. youtube_)" value={startPrefix} onChange={(e) => setStartPrefix(e.target.value)} />
            <div className="row">
              <button type="button" className="btn btn-secondary btn-sm" onClick={handlePreview}>Preview count</button>
              <button type="submit" className="btn btn-primary btn-sm">Save segment</button>
              {previewCount !== null && <span className="badge badge-ok">{previewCount} matching users</span>}
            </div>
          </form>
        </section>
      </div>

      <section className="panel">
        <h2 className="panel-title" style={{ marginBottom: 12 }}>Saved segments ({segments.length})</h2>
        {segments.length === 0 ? (
          <div className="empty-state"><h3>No segments yet</h3><p>Create dynamic segments to reuse across broadcasts and announcements.</p></div>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Name</th><th>Matching Users</th><th>Filters</th><th>Action</th></tr></thead>
              <tbody>
                {segments.map((s) => (
                  <tr key={s.id}>
                    <td><strong>{s.name}</strong><div className="muted">{s.description}</div></td>
                    <td><span className="badge badge-ok">{s.matching_users}</span></td>
                    <td className="mono muted">{JSON.stringify(s.filters)}</td>
                    <td><button type="button" className="btn btn-danger btn-sm" onClick={() => deleteSeg(s.id)}>Delete</button></td>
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
