"use client";

import React, { useCallback, useEffect, useState } from "react";
import { apiRequest, ApiError } from "@/lib/api";

interface CourseItem {
  id: number;
  title: string;
  exam_name: string;
  language: string;
  price_stars: number;
  access_type: string;
  status: string;
  subjects: { id: number; title: string }[];
}

export default function CoursesPage() {
  const [courses, setCourses] = useState<CourseItem[]>([]);
  const [title, setTitle] = useState("");
  const [examName, setExamName] = useState("");
  const [priceStars, setPriceStars] = useState(0);
  const [accessType, setAccessType] = useState("free");
  const [language, setLanguage] = useState("bilingual");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    try { setCourses(await apiRequest<CourseItem[]>("/courses")); }
    catch (err) { setError(err instanceof ApiError ? err.message : "Failed to load courses"); }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null); setNotice(null);
    try {
      await apiRequest("/courses", {
        method: "POST",
        body: JSON.stringify({ title, exam_name: examName, price_stars: Number(priceStars), access_type: accessType, language, status: "published" }),
      });
      setTitle(""); setExamName(""); setPriceStars(0);
      setNotice("Course created & published.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not create course");
    }
  };

  const setStatus = async (id: number, status: string) => {
    await apiRequest(`/courses/${id}/status?status=${status}`, { method: "PATCH" });
    await load();
  };

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">Courses &amp; Content Library</h1>
          <p className="page-desc">Manage bilingual exam-prep courses. Students browse via /courses and /mycourses.</p>
        </div>
      </div>
      {error && <div className="alert alert-error">{error}</div>}
      {notice && <div className="alert alert-ok">{notice}</div>}

      <section className="panel">
        <h2 className="panel-title" style={{ marginBottom: 12 }}>Create course</h2>
        <form onSubmit={handleCreate} className="stack">
          <div className="form-grid cols-2">
            <input className="input" required placeholder="Course title" value={title} onChange={(e) => setTitle(e.target.value)} />
            <input className="input" placeholder="Exam (e.g. UPSC, SSC CGL)" value={examName} onChange={(e) => setExamName(e.target.value)} />
            <select className="select" value={accessType} onChange={(e) => setAccessType(e.target.value)}>
              <option value="free">Free access</option>
              <option value="registration">Requires registration</option>
              <option value="purchase">Paid (Telegram Stars XTR)</option>
              <option value="manual">Manual approval</option>
            </select>
            <div className="row">
              <input type="number" min={0} className="input" style={{ flex: 1 }} placeholder="Price (Stars XTR)" value={priceStars} onChange={(e) => setPriceStars(Number(e.target.value))} />
              <select className="select" style={{ width: 130 }} value={language} onChange={(e) => setLanguage(e.target.value)}>
                <option value="bilingual">EN + HI</option>
                <option value="en">English</option>
                <option value="hi">हिंदी</option>
              </select>
            </div>
          </div>
          <div><button type="submit" className="btn btn-primary">Create course</button></div>
        </form>
      </section>

      <section className="panel">
        <h2 className="panel-title" style={{ marginBottom: 12 }}>Courses ({courses.length})</h2>
        {courses.length === 0 ? (
          <div className="empty-state"><h3>No courses yet</h3><p>Create your first course above, then organize subjects &amp; lessons under Subjects / Chapters / Lessons.</p></div>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Course</th><th>Access / Price</th><th>Subjects</th><th>Status</th><th>Action</th></tr></thead>
              <tbody>
                {courses.map((c) => (
                  <tr key={c.id}>
                    <td><strong>{c.title}</strong><div className="muted">{c.exam_name || "General"} · {c.language}</div></td>
                    <td>{c.price_stars === 0 ? "Free" : `${c.price_stars} ⭐ XTR`} <span className="muted">({c.access_type})</span></td>
                    <td>{c.subjects.length}</td>
                    <td><span className={`badge ${c.status === "published" ? "badge-ok" : "badge-neutral"}`}>{c.status}</span></td>
                    <td>
                      <button type="button" className="btn btn-secondary btn-sm" onClick={() => setStatus(c.id, c.status === "published" ? "archived" : "published")}>
                        {c.status === "published" ? "Archive" : "Publish"}
                      </button>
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
