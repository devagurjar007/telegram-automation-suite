"use client";

import React, { useCallback, useEffect, useState } from "react";
import { apiRequest, ApiError } from "@/lib/api";

interface BotOpt { id: number; name: string; role: string; }
interface MenuBtn {
  label: string;
  row_index: number;
  col_index: number;
  action_type: "menu" | "url" | "message" | "form" | "shop" | "course" | "quiz" | "action" | "back" | "home";
  action_value: string;
  callback_data: string;
  target_menu_id: number | null;
  style: "default" | "primary" | "success" | "danger";
  is_enabled: boolean;
  click_count?: number;
}
interface MenuObj {
  id: number;
  bot_id: number;
  slug: string;
  name: string;
  title_text: string;
  parent_menu_id: number | null;
  is_home: boolean;
  is_enabled: boolean;
  show_back_button: boolean;
  show_home_button: boolean;
  items: MenuBtn[];
  validation_issues: string[];
}

export default function MenuBuilderPage() {
  const [bots, setBots] = useState<BotOpt[]>([]);
  const [menus, setMenus] = useState<MenuObj[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [draftItems, setDraftItems] = useState<MenuBtn[]>([]);
  const [newName, setNewName] = useState("");
  const [newTitle, setNewTitle] = useState("Choose an option:");
  const [newIsHome, setNewIsHome] = useState(true);
  const [botId, setBotId] = useState<number | "">("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [b, m] = await Promise.all([
        apiRequest<BotOpt[]>("/bots"),
        apiRequest<MenuObj[]>("/menus"),
      ]);
      const working = b.filter((x) => x.role === "working");
      setBots(working.length ? working : b);
      setMenus(m);
      if (botId === "" && (working.length ? working[0] : b[0])) {
        setBotId((working.length ? working[0] : b[0]).id);
      }
      if (selectedId === null && m.length > 0) {
        setSelectedId(m[0].id);
        setDraftItems(m[0].items.map((i) => ({ ...i, callback_data: i.callback_data || "" })));
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load menus");
    }
  }, [botId, selectedId]);

  useEffect(() => { void load(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const selected = menus.find((m) => m.id === selectedId) || null;

  const pickMenu = (m: MenuObj) => {
    setSelectedId(m.id);
    setDraftItems(m.items.map((i) => ({ ...i, callback_data: i.callback_data || "" })));
    setError(null); setNotice(null);
  };

  const handleCreateMenu = async (e: React.FormEvent) => {
    e.preventDefault();
    if (botId === "") { setError("Register a working bot first."); return; }
    setError(null); setNotice(null);
    try {
      const created = await apiRequest<MenuObj>("/menus", {
        method: "POST",
        body: JSON.stringify({
          bot_id: Number(botId),
          name: newName,
          title_text: newTitle,
          is_home: newIsHome,
        }),
      });
      setNewName("");
      setMenus((prev) => [...prev, created]);
      pickMenu(created);
      setNotice("Menu created.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not create menu");
    }
  };

  const addButton = () => {
    const nextRow = draftItems.length ? Math.max(...draftItems.map((i) => i.row_index)) + 1 : 0;
    setDraftItems((prev) => [
      ...prev,
      {
        label: "New Button",
        row_index: nextRow,
        col_index: 0,
        action_type: "message",
        action_value: "Button reply text",
        callback_data: `btn_${Date.now().toString(36)}`,
        target_menu_id: null,
        style: "primary",
        is_enabled: true,
      },
    ]);
  };

  const saveButtons = async () => {
    if (!selected) return;
    setError(null); setNotice(null);
    try {
      const updated = await apiRequest<MenuObj>(`/menus/${selected.id}/items`, {
        method: "PUT",
        body: JSON.stringify({
          items: draftItems.map((b) => ({
            ...b,
            callback_data: b.action_type === "url" ? null : (b.callback_data || null),
            target_menu_id: b.action_type === "menu" ? b.target_menu_id : null,
          })),
        }),
      });
      setMenus((prev) => prev.map((m) => (m.id === updated.id ? updated : m)));
      setDraftItems(updated.items.map((i) => ({ ...i, callback_data: i.callback_data || "" })));
      setNotice("Menu buttons saved and validated.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to save buttons");
    }
  };

  const duplicateMenu = async (id: number) => {
    const clone = await apiRequest<MenuObj>(`/menus/${id}/duplicate`, { method: "POST" });
    setMenus((prev) => [...prev, clone]);
    pickMenu(clone);
    setNotice("Menu duplicated.");
  };

  const deleteMenu = async (id: number) => {
    if (!window.confirm("Delete this menu?")) return;
    await apiRequest(`/menus/${id}`, { method: "DELETE" });
    setMenus((prev) => prev.filter((m) => m.id !== id));
    setSelectedId(null);
    setDraftItems([]);
  };

  // Group buttons into rows for Telegram preview
  const previewRows = Array.from(
    draftItems.filter((i) => i.is_enabled).reduce((map, btn) => {
      const arr = map.get(btn.row_index) || [];
      arr.push(btn);
      map.set(btn.row_index, arr);
      return map;
    }, new Map<number, MenuBtn[]>())
  ).sort((a, b) => a[0] - b[0]);

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">Menu &amp; Submenu Builder</h1>
          <p className="page-desc">Build nested inline keyboards with Bot API 9.4 preset button colors (primary, success, danger), validation &amp; click tracking.</p>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}
      {notice && <div className="alert alert-ok">{notice}</div>}

      <section className="panel">
        <h2 className="panel-title" style={{ marginBottom: 12 }}>Create menu</h2>
        <form onSubmit={handleCreateMenu} className="row" style={{ alignItems: "flex-end" }}>
          <div className="field" style={{ minWidth: 160 }}>
            <label htmlFor="mb-bot">Bot</label>
            <select id="mb-bot" className="select" value={botId} onChange={(e) => setBotId(e.target.value ? Number(e.target.value) : "")}>
              {bots.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
            </select>
          </div>
          <div className="field" style={{ flex: 1, minWidth: 160 }}>
            <label htmlFor="mb-name">Menu name</label>
            <input id="mb-name" className="input" required value={newName} onChange={(e) => setNewName(e.target.value)} placeholder="Main Menu" />
          </div>
          <div className="field" style={{ flex: 1, minWidth: 200 }}>
            <label htmlFor="mb-title">Header text</label>
            <input id="mb-title" className="input" required value={newTitle} onChange={(e) => setNewTitle(e.target.value)} />
          </div>
          <label className="checkbox-row">
            <input type="checkbox" checked={newIsHome} onChange={(e) => setNewIsHome(e.target.checked)} />
            Home
          </label>
          <button type="submit" className="btn btn-primary">Create</button>
        </form>
      </section>

      <div className="grid-2">
        <section className="panel stack">
          <div className="row-between">
            <h2 className="panel-title">Menus ({menus.length})</h2>
            {selected && (
              <div className="row">
                <button type="button" className="btn btn-secondary btn-sm" onClick={() => duplicateMenu(selected.id)}>Duplicate</button>
                <button type="button" className="btn btn-danger btn-sm" onClick={() => deleteMenu(selected.id)}>Delete</button>
              </div>
            )}
          </div>
          <div className="row">
            {menus.map((m) => (
              <button
                key={m.id}
                type="button"
                className={`btn btn-sm ${selected?.id === m.id ? "btn-primary" : "btn-secondary"}`}
                onClick={() => pickMenu(m)}
              >
                {m.is_home ? "🏠 " : ""}{m.name}
              </button>
            ))}
          </div>

          {selected && (
            <>
              {selected.validation_issues.length > 0 && (
                <div className="alert alert-error">
                  <strong>Validation warnings:</strong> {selected.validation_issues.join(" • ")}
                </div>
              )}

              <div className="row-between">
                <span className="muted">Editing: <strong>{selected.name}</strong> ({draftItems.length} buttons)</span>
                <div className="row">
                  <button type="button" className="btn btn-secondary btn-sm" onClick={addButton}>+ Add button</button>
                  <button type="button" className="btn btn-primary btn-sm" onClick={saveButtons}>Save buttons</button>
                </div>
              </div>

              <div className="stack" style={{ gap: 10 }}>
                {draftItems.map((btn, idx) => (
                  <div key={idx} className="panel" style={{ padding: 12, background: "var(--bg-surface-muted)" }}>
                    <div className="form-grid cols-2" style={{ gap: 8 }}>
                      <input className="input" placeholder="Label" value={btn.label} onChange={(e) => setDraftItems((p) => p.map((x, i) => i === idx ? { ...x, label: e.target.value } : x))} />
                      <select className="select" value={btn.style} onChange={(e) => setDraftItems((p) => p.map((x, i) => i === idx ? { ...x, style: e.target.value as MenuBtn["style"] } : x))}>
                        <option value="default">Style: Default</option>
                        <option value="primary">Style: Primary (Blue)</option>
                        <option value="success">Style: Success (Green)</option>
                        <option value="danger">Style: Danger (Red)</option>
                      </select>
                      <select className="select" value={btn.action_type} onChange={(e) => setDraftItems((p) => p.map((x, i) => i === idx ? { ...x, action_type: e.target.value as MenuBtn["action_type"] } : x))}>
                        <option value="message">Show message</option>
                        <option value="menu">Open submenu</option>
                        <option value="url">Open URL</option>
                        <option value="form">Open form (M3)</option>
                        <option value="course">Open course (M4)</option>
                        <option value="quiz">Open quiz (M4)</option>
                        <option value="shop">Open shop (M5)</option>
                        <option value="back">Back</option>
                        <option value="home">Home</option>
                      </select>
                      {btn.action_type === "menu" ? (
                        <select className="select" value={btn.target_menu_id ?? ""} onChange={(e) => setDraftItems((p) => p.map((x, i) => i === idx ? { ...x, target_menu_id: e.target.value ? Number(e.target.value) : null } : x))}>
                          <option value="">Target menu…</option>
                          {menus.filter((m) => m.id !== selected.id).map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
                        </select>
                      ) : (
                        <input className="input" placeholder={btn.action_type === "url" ? "https://..." : "Reply text"} value={btn.action_value} onChange={(e) => setDraftItems((p) => p.map((x, i) => i === idx ? { ...x, action_value: e.target.value } : x))} />
                      )}
                      <div className="row">
                        <input type="number" min={0} className="input" style={{ width: 80 }} title="Row index" value={btn.row_index} onChange={(e) => setDraftItems((p) => p.map((x, i) => i === idx ? { ...x, row_index: Number(e.target.value) } : x))} />
                        <span className="muted">row · {btn.click_count || 0} clicks</span>
                      </div>
                      <button type="button" className="btn btn-danger btn-sm" onClick={() => setDraftItems((p) => p.filter((_, i) => i !== idx))}>Remove</button>
                    </div>
                  </div>
                ))}
              </div>
            </>
          )}
        </section>

        <section className="panel stack">
          <h2 className="panel-title">Live Telegram Keyboard Preview</h2>
          <div className="tg-preview">
            <div className="tg-bubble">{selected ? selected.title_text : "Select or create a menu to preview it here."}</div>
            <div className="tg-kbd">
              {previewRows.map(([rowIdx, btns]) => (
                <div key={rowIdx} className="tg-kbd-row">
                  {btns.map((b, i) => (
                    <div key={i} className={`tg-btn style-${b.style}`}>{b.label}</div>
                  ))}
                </div>
              ))}
              {selected && selected.show_home_button && !selected.is_home && (
                <div className="tg-kbd-row"><div className="tg-btn">🏠 Home</div></div>
              )}
            </div>
          </div>
          <p className="muted">Uses official Bot API 9.4 preset button styles (`primary`, `success`, `danger`, `default`). Telegram does not allow arbitrary hex colors.</p>
        </section>
      </div>
    </div>
  );
}
