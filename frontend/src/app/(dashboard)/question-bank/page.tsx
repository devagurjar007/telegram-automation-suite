"use client";

import React, { useCallback, useEffect, useState } from "react";
import { apiRequest, ApiError } from "@/lib/api";

interface BankItem { id: number; name: string; subject: string; }
interface QItem { id: number; bank_id: number; question_text: string; difficulty: string; topic: string; options: { id: number; option_text: string; is_correct: boolean }[]; }
interface ImportReport { total_rows: number; imported: number; failed: number; errors: { row: number; error: string }[]; }

export default function QuestionBankPage() {
  const [banks, setBanks] = useState<BankItem[]>([]);
  const [questions, setQuestions] = useState<QItem[]>([]);
  const [bankId, setBankId] = useState<number | "">("");
  const [bankName, setBankName] = useState("");
  const [report, setReport] = useState<ImportReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [b, q] = await Promise.all([
        apiRequest<BankItem[]>("/question-banks"),
        apiRequest<QItem[]>("/questions"),
      ]);
      setBanks(b); setQuestions(q);
      if (bankId === "" && b[0]) setBankId(b[0].id);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load question bank");
    }
  }, [bankId]);

  useEffect(() => { void load(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const createBank = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!bankName.trim()) return;
    await apiRequest("/question-banks", { method: "POST", body: JSON.stringify({ name: bankName }) });
    setBankName(""); setNotice("Question bank created."); await load();
  };

  const handleImport = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file || !bankId) return;
    setError(null); setReport(null);
    const fd = new FormData();
    fd.append("file", file);
    try {
      const res = await apiRequest<ImportReport>(`/question-banks/${bankId}/import`, { method: "POST", body: fd });
      setReport(res);
      setNotice(`Imported ${res.imported}/${res.total_rows} MCQs.`);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Import failed");
    }
    e.target.value = "";
  };

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">Question Bank ({questions.length} MCQs)</h1>
          <p className="page-desc">English &amp; Hindi Devanagari MCQ repository with validated CSV, XLSX &amp; JSON bulk import.</p>
        </div>
        <div className="row">
          <a className="btn btn-secondary btn-sm" href="/api/v1/question-banks/sample-template?fmt=csv">Sample CSV</a>
          <a className="btn btn-secondary btn-sm" href="/api/v1/question-banks/sample-template?fmt=xlsx">Sample XLSX</a>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}
      {notice && <div className="alert alert-ok">{notice}</div>}

      <div className="grid-2">
        <form onSubmit={createBank} className="panel row">
          <input className="input" style={{ flex: 1 }} placeholder="New question bank name…" value={bankName} onChange={(e) => setBankName(e.target.value)} />
          <button type="submit" className="btn btn-primary btn-sm">Create bank</button>
        </form>
        <div className="panel row">
          <select className="select" style={{ flex: 1 }} value={bankId} onChange={(e) => setBankId(e.target.value ? Number(e.target.value) : "")}>
            {banks.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
          </select>
          <label className="btn btn-secondary btn-sm" style={{ cursor: "pointer" }}>
            Import CSV/XLSX/JSON
            <input type="file" accept=".csv,.xlsx,.json" style={{ display: "none" }} onChange={handleImport} />
          </label>
        </div>
      </div>

      {report && report.errors.length > 0 && (
        <div className="alert alert-error">
          <strong>Row import errors ({report.failed}):</strong>{" "}
          {report.errors.map((er) => `Row ${er.row}: ${er.error}`).join(" • ")}
        </div>
      )}

      <section className="panel">
        <h2 className="panel-title" style={{ marginBottom: 12 }}>Questions</h2>
        {questions.length === 0 ? (
          <div className="empty-state"><h3>No questions yet</h3><p>Create a question bank and import the sample CSV/XLSX/JSON file above.</p></div>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Question</th><th>Topic</th><th>Difficulty</th><th>Options</th></tr></thead>
              <tbody>
                {questions.slice(0, 50).map((q) => (
                  <tr key={q.id}>
                    <td>{q.question_text}</td>
                    <td>{q.topic || "—"}</td>
                    <td><span className="badge badge-neutral">{q.difficulty}</span></td>
                    <td>{q.options.length}</td>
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
