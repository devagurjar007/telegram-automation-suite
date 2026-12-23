"use client";

import React, { useCallback, useEffect, useState } from "react";
import { apiRequest, ApiError } from "@/lib/api";
import { useApp } from "@/lib/theme";

interface OwnerSettings {
  owner_telegram_id: number;
  owner_display_name: string;
  default_timezone: string;
  default_language: string;
  update_retention_days: number;
  notify_new_users: boolean;
  notify_errors: boolean;
  notify_payments: boolean;
  support_terms_text: string;
}

export default function GeneralSettingsPage() {
  const { user, refreshAuth } = useApp();
  const [settings, setSettings] = useState<OwnerSettings | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  // TOTP 2FA state
  const [totpSecret, setTotpSecret] = useState<string | null>(null);
  const [totpUri, setTotpUri] = useState<string | null>(null);
  const [totpCode, setTotpCode] = useState("");

  const load = useCallback(async () => {
    if (!user?.is_owner) return;
    try {
      const data = await apiRequest<OwnerSettings>("/settings");
      setSettings(data);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load settings");
    }
  }, [user]);

  useEffect(() => {
    void load();
  }, [load]);

  if (!user?.is_owner) {
    return <div className="panel alert alert-error">Owner-only access required.</div>;
  }

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!settings) return;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await apiRequest<OwnerSettings>("/settings", {
        method: "PUT",
        body: JSON.stringify({
          owner_display_name: settings.owner_display_name,
          default_timezone: settings.default_timezone,
          default_language: settings.default_language,
          update_retention_days: settings.update_retention_days,
          notify_new_users: settings.notify_new_users,
          notify_errors: settings.notify_errors,
          notify_payments: settings.notify_payments,
          support_terms_text: settings.support_terms_text,
        }),
      });
      setSettings(updated);
      setNotice("Owner settings saved.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Save failed");
    } finally {
      setSaving(false);
    }
  };

  const handleStartTotp = async () => {
    setError(null);
    try {
      const res = await apiRequest<{ secret: string; otpauth_uri: string }>("/auth/totp/setup", {
        method: "POST",
      });
      setTotpSecret(res.secret);
      setTotpUri(res.otpauth_uri);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not start 2FA setup");
    }
  };

  const handleEnableTotp = async () => {
    setError(null);
    try {
      await apiRequest("/auth/totp/enable", {
        method: "POST",
        body: JSON.stringify({ code: totpCode }),
      });
      setTotpSecret(null);
      setTotpUri(null);
      setTotpCode("");
      setNotice("Two-factor authentication enabled.");
      await refreshAuth();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Invalid code");
    }
  };

  const handleDisableTotp = async () => {
    if (!window.confirm("Disable TOTP 2FA on your owner account?")) return;
    try {
      await apiRequest("/auth/totp/disable", {
        method: "POST",
        body: JSON.stringify({ code: totpCode }),
      });
      setTotpCode("");
      setNotice("Two-factor authentication disabled.");
      await refreshAuth();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Invalid code");
    }
  };

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">General Settings</h1>
          <p className="page-desc">
            Immutable primary owner Telegram ID:{" "}
            <span className="mono" style={{ fontWeight: 700 }}>{settings?.owner_telegram_id ?? user.telegram_user_id}</span>
          </p>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}
      {notice && <div className="alert alert-ok">{notice}</div>}

      {settings && (
        <section className="panel">
          <form onSubmit={handleSave} className="stack">
            <div className="form-grid cols-2">
              <div className="field">
                <label htmlFor="os-name">Owner display name</label>
                <input
                  id="os-name"
                  className="input"
                  value={settings.owner_display_name}
                  onChange={(e) => setSettings({ ...settings, owner_display_name: e.target.value })}
                />
              </div>
              <div className="field">
                <label htmlFor="os-tz">Default timezone</label>
                <input
                  id="os-tz"
                  className="input mono"
                  value={settings.default_timezone}
                  onChange={(e) => setSettings({ ...settings, default_timezone: e.target.value })}
                />
              </div>
              <div className="field">
                <label htmlFor="os-lang">Default language</label>
                <select
                  id="os-lang"
                  className="select"
                  value={settings.default_language}
                  onChange={(e) => setSettings({ ...settings, default_language: e.target.value })}
                >
                  <option value="en">English</option>
                  <option value="hi">हिंदी (Hindi)</option>
                </select>
              </div>
              <div className="field">
                <label htmlFor="os-ret">Processed update retention (days)</label>
                <input
                  id="os-ret"
                  type="number"
                  min={1}
                  max={365}
                  className="input"
                  value={settings.update_retention_days}
                  onChange={(e) =>
                    setSettings({ ...settings, update_retention_days: Number(e.target.value) })
                  }
                />
              </div>
            </div>

            <div className="field">
              <label htmlFor="os-terms">Default /terms &amp; Stars refund policy text</label>
              <textarea
                id="os-terms"
                className="textarea"
                value={settings.support_terms_text}
                onChange={(e) => setSettings({ ...settings, support_terms_text: e.target.value })}
              />
            </div>

            <div className="stack" style={{ gap: 6 }}>
              <label className="checkbox-row">
                <input
                  type="checkbox"
                  checked={settings.notify_errors}
                  onChange={(e) => setSettings({ ...settings, notify_errors: e.target.checked })}
                />
                Alert me on critical bot errors
              </label>
              <label className="checkbox-row">
                <input
                  type="checkbox"
                  checked={settings.notify_payments}
                  onChange={(e) => setSettings({ ...settings, notify_payments: e.target.checked })}
                />
                Alert me on Telegram Stars purchases &amp; refunds
              </label>
              <label className="checkbox-row">
                <input
                  type="checkbox"
                  checked={settings.notify_new_users}
                  onChange={(e) => setSettings({ ...settings, notify_new_users: e.target.checked })}
                />
                Alert me on every new user start
              </label>
            </div>

            <div>
              <button type="submit" className="btn btn-primary" disabled={saving}>
                {saving ? "Saving…" : "Save settings"}
              </button>
            </div>
          </form>
        </section>
      )}

      <section className="panel">
        <div className="panel-header">
          <h2 className="panel-title">Two-Factor Authentication (TOTP)</h2>
          <span className={`badge ${user.totp_enabled ? "badge-ok" : "badge-warn"}`}>
            {user.totp_enabled ? "Enabled" : "Optional / Off"}
          </span>
        </div>

        {!user.totp_enabled ? (
          <div className="stack">
            {!totpSecret ? (
              <div>
                <button type="button" className="btn btn-secondary" onClick={handleStartTotp}>
                  Set up authenticator app
                </button>
              </div>
            ) : (
              <div className="stack">
                <div className="alert alert-info">
                  Add this secret key to your authenticator app: <strong className="mono">{totpSecret}</strong>
                  <div className="muted mono" style={{ marginTop: 6, wordBreak: "break-all" }}>{totpUri}</div>
                </div>
                <div className="row">
                  <input
                    className="input mono"
                    style={{ maxWidth: 200 }}
                    placeholder="6-digit code"
                    value={totpCode}
                    onChange={(e) => setTotpCode(e.target.value)}
                  />
                  <button type="button" className="btn btn-primary" onClick={handleEnableTotp}>
                    Verify &amp; enable
                  </button>
                </div>
              </div>
            )}
          </div>
        ) : (
          <div className="row">
            <input
              className="input mono"
              style={{ maxWidth: 200 }}
              placeholder="Current 6-digit code"
              value={totpCode}
              onChange={(e) => setTotpCode(e.target.value)}
            />
            <button type="button" className="btn btn-danger" onClick={handleDisableTotp}>
              Disable 2FA
            </button>
          </div>
        )}
      </section>
    </div>
  );
}
