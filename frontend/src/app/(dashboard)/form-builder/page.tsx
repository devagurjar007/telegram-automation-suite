"use client";

import React, { useCallback, useEffect, useState } from "react";
import { apiRequest, ApiError } from "@/lib/api";

interface BotOpt { id: number; name: string; role: string; }
interface FieldInput {
  field_key: string;
  label: string;
  field_type: "short_text" | "long_text" | "number" | "email" | "phone" | "date" | "single_choice" | "multi_choice" | "file_upload" | "consent";
  is_required: boolean;
  step_index: number;
  options: string[];
  condition_field_key: string;
  condition_equals: string;
}
interface FormItem {
  id: number;
  bot_id: number;
  slug: string;
  title: string;
  purpose: string;
  allow_duplicates: boolean;
  require_consent: boolean;
  auto_tag_slug: string | null;
  is_enabled: boolean;
  submission_count: number;
  fields: FieldInput[];
}

export default function FormBuilderPage() {
  const [bots, setBots] = useState<BotOpt[]>([]);
  const [forms, setForms] = useState<FormItem[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [draftFields, setDraftFields] = useState<FieldInput[]>([]);
  const [botId, setBotId] = useState<number | "">("");
  const [title, setTitle] = useState("");
  const [purpose, setPurpose] = useState("registration");
  const [autoTag, setAutoTag] = useState("");
  const [allowDup, setAllowDup] = useState(false);
  const [requireConsent, setRequireConsent] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [b, f] = await Promise.all([
        apiRequest<BotOpt[]>("/bots"),
        apiRequest<FormItem[]>("/forms"),
      ]);
      const working = b.filter((x) => x.role === "working");
      setBots(working.length ? working : b);
      setForms(f);
      if (botId === "" && (working.length ? working[0] : b[0])) {
        setBotId((working.length ? working[0] : b[0]).id);
      }
      if (selectedId === null && f.length > 0) {
        setSelectedId(f[0].id);
        setDraftFields(
          f[0].fields.map((x) => ({
            ...x,
            condition_field_key: x.condition_field_key || "",
            condition_equals: x.condition_equals || "",
          }))
        );
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load forms");
    }
  }, [botId, selectedId]);

  useEffect(() => { void load(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const selected = forms.find((f) => f.id === selectedId) || null;

  const pickForm = (f: FormItem) => {
    setSelectedId(f.id);
    setDraftFields(
      f.fields.map((x) => ({
        ...x,
        condition_field_key: x.condition_field_key || "",
        condition_equals: x.condition_equals || "",
      }))
    );
    setError(null); setNotice(null);
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (botId === "") { setError("Register a working bot first."); return; }
    setError(null); setNotice(null);
    try {
      const created = await apiRequest<FormItem>("/forms", {
        method: "POST",
        body: JSON.stringify({
          bot_id: Number(botId),
          title,
          purpose,
          auto_tag_slug: autoTag.trim() || null,
          allow_duplicates: allowDup,
          require_consent: requireConsent,
          fields: [
            { field_key: "full_name", label: "Full Name", field_type: "short_text", is_required: true, step_index: 0, options: [] },
            { field_key: "phone", label: "Phone Number", field_type: "phone", is_required: true, step_index: 0, options: [] },
          ],
        }),
      });
      setTitle("");
      setForms((p) => [created, ...p]);
      pickForm(created);
      setNotice(`Form created! Students can start it with /form ${created.slug}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not create form");
    }
  };

  const addField = () => {
    const idx = draftFields.length + 1;
    setDraftFields((p) => [
      ...p,
      {
        field_key: `field_${idx}`,
        label: `Question ${idx}`,
        field_type: "short_text",
        is_required: true,
        step_index: 0,
        options: [],
        condition_field_key: "",
        condition_equals: "",
      },
    ]);
  };

  const saveFields = async () => {
    if (!selected) return;
    setError(null); setNotice(null);
    try {
      const updated = await apiRequest<FormItem>(`/forms/${selected.id}/fields`, {
        method: "PUT",
        body: JSON.stringify({
          fields: draftFields.map((f, i) => ({
            ...f,
            order_index: i,
            condition_field_key: f.condition_field_key.trim() || null,
            condition_equals: f.condition_equals.trim() || null,
          })),
        }),
      });
      setForms((p) => p.map((x) => (x.id === updated.id ? updated : x)));
      setNotice("Form fields saved.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save fields");
    }
  };

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">Form Builder</h1>
          <p className="page-desc">No-code multi-step conditional forms with validation, consent, and UTF-8 CSV / XLSX exports.</p>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}
      {notice && <div className="alert alert-ok">{notice}</div>}

      <section className="panel">
        <h2 className="panel-title" style={{ marginBottom: 12 }}>Create new form</h2>
        <form onSubmit={handleCreate} className="stack">
          <div className="form-grid cols-2">
            <div className="field">
              <label htmlFor="fb-bot">Bot</label>
              <select id="fb-bot" className="select" value={botId} onChange={(e) => setBotId(e.target.value ? Number(e.target.value) : "")}>
                {bots.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
              </select>
            </div>
            <div className="field">
              <label htmlFor="fb-title">Form title</label>
              <input id="fb-title" className="input" required value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Student Batch Registration" />
            </div>
            <div className="field">
              <label htmlFor="fb-purpose">Purpose</label>
              <select id="fb-purpose" className="select" value={purpose} onChange={(e) => setPurpose(e.target.value)}>
                <option value="registration">Student registration</option>
                <option value="enquiry">Course enquiry</option>
                <option value="feedback">Feedback</option>
                <option value="scholarship">Scholarship / admission</option>
                <option value="test_registration">Test registration</option>
              </select>
            </div>
            <div className="field">
              <label htmlFor="fb-tag">Auto-tag slug on approval (optional)</label>
              <input id="fb-tag" className="input mono" value={autoTag} onChange={(e) => setAutoTag(e.target.value)} placeholder="upsc-2027" />
            </div>
          </div>
          <div className="row">
            <label className="checkbox-row"><input type="checkbox" checked={allowDup} onChange={(e) => setAllowDup(e.target.checked)} /> Allow duplicate submissions</label>
            <label className="checkbox-row"><input type="checkbox" checked={requireConsent} onChange={(e) => setRequireConsent(e.target.checked)} /> Require consent</label>
          </div>
          <div><button type="submit" className="btn btn-primary">Create form</button></div>
        </form>
      </section>

      <section className="panel stack">
        <div className="row-between">
          <h2 className="panel-title">Forms ({forms.length})</h2>
          {selected && (
            <div className="row">
              <a className="btn btn-secondary btn-sm" href={`/api/v1/forms/${selected.id}/export?fmt=csv`}>Export CSV</a>
              <a className="btn btn-secondary btn-sm" href={`/api/v1/forms/${selected.id}/export?fmt=xlsx`}>Export XLSX</a>
            </div>
          )}
        </div>

        <div className="row">
          {forms.map((f) => (
            <button key={f.id} type="button" className={`btn btn-sm ${selected?.id === f.id ? "btn-primary" : "btn-secondary"}`} onClick={() => pickForm(f)}>
              {f.title} ({f.submission_count})
            </button>
          ))}
        </div>

        {selected && (
          <div className="stack">
            <div className="row-between">
              <span className="muted">Bot command: <strong className="mono">/form {selected.slug}</strong></span>
              <div className="row">
                <button type="button" className="btn btn-secondary btn-sm" onClick={addField}>+ Add field</button>
                <button type="button" className="btn btn-primary btn-sm" onClick={saveFields}>Save fields</button>
              </div>
            </div>

            {draftFields.map((fld, idx) => (
              <div key={idx} className="panel" style={{ padding: 12, background: "var(--bg-surface-muted)" }}>
                <div className="form-grid cols-2" style={{ gap: 8 }}>
                  <input className="input mono" placeholder="field_key" value={fld.field_key} onChange={(e) => setDraftFields((p) => p.map((x, i) => i === idx ? { ...x, field_key: e.target.value } : x))} />
                  <input className="input" placeholder="Question label" value={fld.label} onChange={(e) => setDraftFields((p) => p.map((x, i) => i === idx ? { ...x, label: e.target.value } : x))} />
                  <select className="select" value={fld.field_type} onChange={(e) => setDraftFields((p) => p.map((x, i) => i === idx ? { ...x, field_type: e.target.value as FieldInput["field_type"] } : x))}>
                    <option value="short_text">Short text</option>
                    <option value="long_text">Long text</option>
                    <option value="number">Number</option>
                    <option value="email">Email</option>
                    <option value="phone">Phone</option>
                    <option value="date">Date (YYYY-MM-DD)</option>
                    <option value="single_choice">Single choice</option>
                    <option value="multi_choice">Multiple choice</option>
                    <option value="file_upload">File upload</option>
                    <option value="consent">Consent checkbox</option>
                  </select>
                  <input className="input" placeholder="Options (comma-separated for choice)" value={fld.options.join(", ")} onChange={(e) => setDraftFields((p) => p.map((x, i) => i === idx ? { ...x, options: e.target.value.split(",").map((s) => s.trim()).filter(Boolean) } : x))} />
                  <input className="input mono" placeholder="Show only if field_key =" value={fld.condition_field_key} onChange={(e) => setDraftFields((p) => p.map((x, i) => i === idx ? { ...x, condition_field_key: e.target.value } : x))} />
                  <div className="row">
                    <input className="input" style={{ flex: 1 }} placeholder="equals value" value={fld.condition_equals} onChange={(e) => setDraftFields((p) => p.map((x, i) => i === idx ? { ...x, condition_equals: e.target.value } : x))} />
                    <button type="button" className="btn btn-danger btn-sm" onClick={() => setDraftFields((p) => p.filter((_, i) => i !== idx))}>Remove</button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
