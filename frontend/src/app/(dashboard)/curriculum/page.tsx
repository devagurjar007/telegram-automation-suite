"use client";

import React, { useCallback, useEffect, useState } from "react";
import { apiRequest, ApiError } from "@/lib/api";

interface CourseTree {
  id: number;
  title: string;
  subjects: {
    id: number;
    title: string;
    chapters: {
      id: number;
      title: string;
      lessons: { id: number; title: string; resources: { id: number; title: string; resource_type: string }[] }[];
    }[];
  }[];
}

export default function CurriculumPage() {
  const [courses, setCourses] = useState<CourseTree[]>([]);
  const [courseId, setCourseId] = useState<number | "">("");
  const [subjectTitle, setSubjectTitle] = useState("");
  const [batchName, setBatchName] = useState("");
  const [enrolTgId, setEnrolTgId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const c = await apiRequest<CourseTree[]>("/courses");
      setCourses(c);
      if (courseId === "" && c[0]) setCourseId(c[0].id);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load curriculum");
    }
  }, [courseId]);

  useEffect(() => { void load(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const addSubject = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!courseId || !subjectTitle.trim()) return;
    await apiRequest(`/courses/${courseId}/subjects`, { method: "POST", body: JSON.stringify({ title: subjectTitle }) });
    setSubjectTitle(""); setNotice("Subject added."); await load();
  };

  const addBatch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!courseId || !batchName.trim()) return;
    await apiRequest("/batches", { method: "POST", body: JSON.stringify({ course_id: Number(courseId), name: batchName }) });
    setBatchName(""); setNotice("Batch created.");
  };

  const enrol = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!courseId || !enrolTgId.trim()) return;
    setError(null);
    try {
      await apiRequest("/enrolments", { method: "POST", body: JSON.stringify({ course_id: Number(courseId), telegram_user_id: Number(enrolTgId) }) });
      setEnrolTgId(""); setNotice("Student enrolled in course.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Enrolment failed");
    }
  };

  const active = courses.find((c) => c.id === courseId);

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">Subjects / Chapters / Lessons &amp; Batches</h1>
          <p className="page-desc">Organize course hierarchy and enrol students manually or via approved registrations.</p>
        </div>
      </div>
      {error && <div className="alert alert-error">{error}</div>}
      {notice && <div className="alert alert-ok">{notice}</div>}

      <div className="panel">
        <div className="field" style={{ maxWidth: 360 }}>
          <label htmlFor="cur-course">Select course</label>
          <select id="cur-course" className="select" value={courseId} onChange={(e) => setCourseId(e.target.value ? Number(e.target.value) : "")}>
            {courses.map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
          </select>
        </div>
      </div>

      <div className="grid-2">
        <form onSubmit={addSubject} className="panel row">
          <input className="input" style={{ flex: 1 }} placeholder="Add subject (e.g. Indian Polity)" value={subjectTitle} onChange={(e) => setSubjectTitle(e.target.value)} />
          <button type="submit" className="btn btn-primary btn-sm">Add subject</button>
        </form>
        <form onSubmit={addBatch} className="panel row">
          <input className="input" style={{ flex: 1 }} placeholder="New batch (e.g. Morning 2027)" value={batchName} onChange={(e) => setBatchName(e.target.value)} />
          <button type="submit" className="btn btn-secondary btn-sm">Add batch</button>
        </form>
      </div>

      <form onSubmit={enrol} className="panel row">
        <input className="input mono" style={{ flex: 1, maxWidth: 320 }} placeholder="Student Telegram numeric ID" value={enrolTgId} onChange={(e) => setEnrolTgId(e.target.value)} />
        <button type="submit" className="btn btn-primary btn-sm">Enrol student</button>
      </form>

      {active && (
        <section className="panel stack">
          <h2 className="panel-title">{active.title} — Syllabus ({active.subjects.length} subjects)</h2>
          {active.subjects.length === 0 ? (
            <p className="muted">No subjects added yet.</p>
          ) : active.subjects.map((s) => (
            <div key={s.id} className="panel" style={{ background: "var(--bg-surface-muted)", padding: 12 }}>
              <strong>{s.title}</strong>
              <div className="muted">{s.chapters.length} chapters</div>
            </div>
          ))}
        </section>
      )}
    </div>
  );
}
