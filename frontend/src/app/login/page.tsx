"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { apiRequest, ApiError } from "@/lib/api";
import { StaffUser, useApp } from "@/lib/theme";

export default function LoginPage() {
  const router = useRouter();
  const { setSessionUser, lang, toggleLang, theme, toggleTheme } = useApp();
  const [mode, setMode] = useState<"password" | "magic">("password");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [totpCode, setTotpCode] = useState("");
  const [magicToken, setMagicToken] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handlePasswordSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res = await apiRequest<{ user: StaffUser; csrf_token: string }>("/auth/login", {
        method: "POST",
        body: JSON.stringify({
          email,
          password,
          totp_code: totpCode.trim() || undefined,
        }),
      });
      setSessionUser(res.user, res.csrf_token);
      router.replace("/");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Sign-in failed");
    } finally {
      setLoading(false);
    }
  };

  const handleMagicSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res = await apiRequest<{ user: StaffUser; csrf_token: string }>("/auth/magic", {
        method: "POST",
        body: JSON.stringify({ token: magicToken.trim() }),
      });
      setSessionUser(res.user, res.csrf_token);
      router.replace("/");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Invalid or expired login token");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="auth-page">
      <div className="auth-card">
        <div className="row-between" style={{ marginBottom: 18 }}>
          <div className="brand-mark">
            <div className="brand-icon">TG</div>
            <div>
              <h1 style={{ margin: 0, fontSize: 18, fontWeight: 700 }}>
                {lang === "hi" ? "निजी मालिक लॉगिन" : "Private Owner Sign In"}
              </h1>
              <div className="muted">
                {lang === "hi" ? "पर्सनल टेलीग्राम ऑटोमेशन सूट" : "Single-owner control panel"}
              </div>
            </div>
          </div>
          <div className="row">
            <button type="button" className="btn btn-secondary btn-sm" onClick={toggleLang}>
              {lang === "en" ? "हिंदी" : "EN"}
            </button>
            <button type="button" className="btn btn-secondary btn-sm" onClick={toggleTheme}>
              {theme === "light" ? "Dark" : "Light"}
            </button>
          </div>
        </div>

        <div className="tabs" role="tablist">
          <button
            type="button"
            role="tab"
            aria-selected={mode === "password"}
            className={`tab-btn ${mode === "password" ? "active" : ""}`}
            onClick={() => { setMode("password"); setError(null); }}
          >
            {lang === "hi" ? "ईमेल और पासवर्ड" : "Password"}
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === "magic"}
            className={`tab-btn ${mode === "magic" ? "active" : ""}`}
            onClick={() => { setMode("magic"); setError(null); }}
          >
            {lang === "hi" ? "कंट्रोल बॉट टोकन" : "Control Bot Token"}
          </button>
        </div>

        {error && (
          <div className="alert alert-error" role="alert" style={{ marginBottom: 14 }}>
            {error}
          </div>
        )}

        {mode === "password" ? (
          <form onSubmit={handlePasswordSubmit} className="stack">
            <div className="field">
              <label htmlFor="login-email">{lang === "hi" ? "ईमेल" : "Email"}</label>
              <input
                id="login-email"
                type="email"
                className="input"
                autoComplete="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="owner@example.com"
              />
            </div>

            <div className="field">
              <label htmlFor="login-password">{lang === "hi" ? "पासवर्ड" : "Password"}</label>
              <input
                id="login-password"
                type="password"
                className="input"
                autoComplete="current-password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </div>

            <div className="field">
              <label htmlFor="login-totp">
                {lang === "hi" ? "2FA कोड (यदि सक्षम हो)" : "2FA Code (if enabled)"}
              </label>
              <input
                id="login-totp"
                type="text"
                inputMode="numeric"
                className="input mono"
                autoComplete="one-time-code"
                value={totpCode}
                onChange={(e) => setTotpCode(e.target.value)}
                placeholder="6-digit code"
              />
            </div>

            <button type="submit" className="btn btn-primary" disabled={loading}>
              {loading
                ? (lang === "hi" ? "साइन इन हो रहा है…" : "Signing in…")
                : (lang === "hi" ? "साइन इन करें" : "Sign in")}
            </button>
          </form>
        ) : (
          <form onSubmit={handleMagicSubmit} className="stack">
            <div className="alert alert-info">
              {lang === "hi"
                ? "अपने निजी Owner Control Bot में /login भेजें और 5 मिनट का वन-टाइम टोकन यहाँ पेस्ट करें।"
                : "Send /login to your private Owner Control Bot and paste the 5-minute single-use token below."}
            </div>
            <div className="field">
              <label htmlFor="magic-token">
                {lang === "hi" ? "वन-टाइम टोकन" : "One-time token"}
              </label>
              <input
                id="magic-token"
                type="text"
                className="input mono"
                required
                value={magicToken}
                onChange={(e) => setMagicToken(e.target.value)}
                placeholder="Paste token from Control Bot"
              />
            </div>
            <button type="submit" className="btn btn-primary" disabled={loading}>
              {loading ? "Verifying…" : lang === "hi" ? "टोकन से लॉगिन करें" : "Sign in with token"}
            </button>
          </form>
        )}

        <p className="muted" style={{ marginTop: 18, marginBottom: 0, textAlign: "center" }}>
          {lang === "hi"
            ? "पब्लिक रजिस्ट्रेशन बंद है। केवल अधिकृत मालिक और आमंत्रित स्टाफ़।"
            : "Public signup is disabled. Owner & invited staff only."}
        </p>
      </div>
    </div>
  );
}
