"use client";

import React, { useCallback, useEffect, useState } from "react";
import { apiRequest, ApiError } from "@/lib/api";

interface TestOpt { id: number; title: string; }
interface ResultRow {
  attempt_id: number;
  telegram_user_id: number;
  score: number;
  max_score: number;
  correct: number;
  incorrect: number;
  unattempted: number;
  accuracy_pct: number;
  time_taken_seconds: number;
}

export default function TestResultsPage() {
  const [tests, setTests] = useState<TestOpt[]>([]);
  const [testId, setTestId] = useState<number | "">("");
  const [results, setResults] = useState<ResultRow[]>([]);
  const [error, setError] = useState<string | null>(null);

  const loadTests = useCallback(async () => {
    try {
      const t = await apiRequest<TestOpt[]>("/tests");
      setTests(t);
      if (t[0]) {
        setTestId(t[0].id);
        setResults(await apiRequest<ResultRow[]>(`/tests/${t[0].id}/results`));
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load results");
    }
  }, []);

  useEffect(() => { void loadTests(); }, [loadTests]);

  const pickTest = async (id: number) => {
    setTestId(id);
    setResults(await apiRequest<ResultRow[]>(`/tests/${id}/results`));
  };

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">Test Attempts &amp; Results</h1>
          <p className="page-desc">Strictly server-graded results with UTF-8 CSV and XLSX exports.</p>
        </div>
        {testId !== "" && (
          <div className="row">
            <a className="btn btn-secondary btn-sm" href={`/api/v1/tests/${testId}/results/export?fmt=csv`}>Export CSV</a>
            <a className="btn btn-secondary btn-sm" href={`/api/v1/tests/${testId}/results/export?fmt=xlsx`}>Export XLSX</a>
          </div>
        )}
      </div>
      {error && <div className="alert alert-error">{error}</div>}
      <div className="panel">
        <select className="select" style={{ maxWidth: 360 }} value={testId} onChange={(e) => pickTest(Number(e.target.value))}>
          {tests.map((t) => <option key={t.id} value={t.id}>{t.title}</option>)}
        </select>
      </div>
      <section className="panel">
        {results.length === 0 ? (
          <div className="empty-state"><h3>No attempts yet</h3><p>Student scores will appear here once tests are completed and graded server-side.</p></div>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>User ID</th><th>Score</th><th>Correct / Wrong</th><th>Accuracy</th><th>Time</th></tr></thead>
              <tbody>
                {results.map((r) => (
                  <tr key={r.attempt_id}>
                    <td className="mono">{r.telegram_user_id}</td>
                    <td><strong>{r.score}</strong> / {r.max_score}</td>
                    <td>{r.correct} / {r.incorrect} ({r.unattempted} skipped)</td>
                    <td>{r.accuracy_pct}%</td>
                    <td>{r.time_taken_seconds}s</td>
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
