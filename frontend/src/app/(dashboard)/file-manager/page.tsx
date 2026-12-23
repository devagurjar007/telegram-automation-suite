"use client";

import React, { useCallback, useEffect, useState } from "react";
import { apiRequest, ApiError } from "@/lib/api";

interface FileRow { id: string; original_filename: string; mime_type: string; size_bytes: number; sha256: string; created_at: string; }

export default function FileManagerPage() {
  const [files, setFiles] = useState<FileRow[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    try { setFiles(await apiRequest<FileRow[]>("/files")); }
    catch (err) { setError(err instanceof ApiError ? err.message : "Failed to load files"); }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setError(null); setNotice(null);
    const fd = new FormData();
    fd.append("file", file);
    try {
      await apiRequest("/files", { method: "POST", body: fd });
      setNotice(`Uploaded ${file.name} with SHA-256 verification.`);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Upload failed");
    }
    e.target.value = "";
  };

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">File Manager ({files.length})</h1>
          <p className="page-desc">Streaming uploads stored outside web root with SHA-256 checksums. Hosted Bot API caps uploads at 50 MB.</p>
        </div>
        <label className="btn btn-primary btn-sm" style={{ cursor: "pointer" }}>
          Upload file
          <input type="file" style={{ display: "none" }} onChange={handleUpload} />
        </label>
      </div>
      {error && <div className="alert alert-error">{error}</div>}
      {notice && <div className="alert alert-ok">{notice}</div>}

      <section className="panel">
        {files.length === 0 ? (
          <div className="empty-state"><h3>No files uploaded yet</h3><p>Upload course PDFs, notes, or images to attach to lessons and digital products.</p></div>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Filename</th><th>Size</th><th>SHA-256</th><th>Action</th></tr></thead>
              <tbody>
                {files.map((f) => (
                  <tr key={f.id}>
                    <td><strong>{f.original_filename}</strong><div className="muted">{f.mime_type}</div></td>
                    <td>{(f.size_bytes / 1024).toFixed(1)} KB</td>
                    <td className="mono muted">{f.sha256.slice(0, 14)}…</td>
                    <td><a className="btn btn-secondary btn-sm" href={`/api/v1/files/${f.id}/download`}>Download</a></td>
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
