"use client";

import React, { useCallback, useEffect, useState } from "react";
import { apiRequest, ApiError } from "@/lib/api";

interface SeriesItem { id: number; title: string; exam_name: string; price_stars: number; status: string; }

export default function TestSeriesPage() {
  const [series, setSeries] = useState<SeriesItem[]>([]);
  const [title, setTitle] = useState("");
  const [examName, setExamName] = useState("");
  const [priceStars, setPriceStars] = useState(0);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try { setSeries(await apiRequest<SeriesItem[]>("/test-series")); }
    catch (err) { setError(err instanceof ApiError ? err.message : "Failed to load test series"); }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    await apiRequest("/test-series", { method: "POST", body: JSON.stringify({ title, exam_name: examName, price_stars: Number(priceStars) }) });
    setTitle(""); setExamName(""); setPriceStars(0); await load();
  };

  return (
    <div className="stack">
      <div className="page-header"><div><h1 className="page-title">Test Series</h1><p className="page-desc">Bundle mock tests into exam-targeted test series (XTR Stars pricing ready for M5).</p></div></div>
      {error && <div className="alert alert-error">{error}</div>}
      <form onSubmit={handleCreate} className="panel row">
        <input className="input" style={{ flex: 1 }} required placeholder="Series title" value={title} onChange={(e) => setTitle(e.target.value)} />
        <input className="input" style={{ width: 160 }} placeholder="Exam" value={examName} onChange={(e) => setExamName(e.target.value)} />
        <input type="number" min={0} className="input" style={{ width: 130 }} placeholder="Stars XTR" value={priceStars} onChange={(e) => setPriceStars(Number(e.target.value))} />
        <button type="submit" className="btn btn-primary btn-sm">Create</button>
      </form>
      <section className="panel">
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Series</th><th>Exam</th><th>Price</th><th>Status</th></tr></thead>
            <tbody>
              {series.map((s) => (
                <tr key={s.id}><td><strong>{s.title}</strong></td><td>{s.exam_name || "—"}</td><td>{s.price_stars === 0 ? "Free" : `${s.price_stars} ⭐ XTR`}</td><td><span className="badge badge-neutral">{s.status}</span></td></tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
