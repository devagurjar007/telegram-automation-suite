"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { NAV_GROUPS } from "@/lib/nav";
import { useApp } from "@/lib/theme";

function MenuIcon() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
      <line x1="3" y1="6" x2="21" y2="6" />
      <line x1="3" y1="12" x2="21" y2="12" />
      <line x1="3" y1="18" x2="21" y2="18" />
    </svg>
  );
}

function CloseIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
      <line x1="18" y1="6" x2="6" y2="18" />
      <line x1="6" y1="6" x2="18" y2="18" />
    </svg>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { theme, toggleTheme, lang, toggleLang, user, authLoading, logout } = useApp();
  const [drawerOpen, setDrawerOpen] = useState(false);

  useEffect(() => {
    setDrawerOpen(false);
  }, [pathname]);

  useEffect(() => {
    if (!authLoading && !user) {
      router.replace("/login");
    }
  }, [authLoading, user, router]);

  if (authLoading) {
    return (
      <div className="auth-page">
        <div className="muted">{lang === "hi" ? "सत्र सत्यापित हो रहा है…" : "Verifying owner session…"}</div>
      </div>
    );
  }

  if (!user) {
    return null;
  }

  const handleLogout = async () => {
    await logout();
    router.replace("/login");
  };

  return (
    <div className="app-shell">
      {drawerOpen && (
        <div
          className="sidebar-backdrop"
          onClick={() => setDrawerOpen(false)}
          aria-hidden="true"
        />
      )}

      <aside className={`sidebar ${drawerOpen ? "open" : ""}`} aria-label="Main navigation">
        <div className="sidebar-brand">
          <div className="brand-mark">
            <div className="brand-icon">TG</div>
            <div>
              <div className="brand-title">
                {lang === "hi" ? "पर्सनल टेलीग्राम सूट" : "Personal TG Suite"}
              </div>
              <div className="brand-sub">
                {user.is_owner
                  ? lang === "hi" ? "मालिक मोड • सभी मॉड्यूल" : "Owner-only • All unlocked"
                  : user.role_name}
              </div>
            </div>
          </div>
          <button
            type="button"
            className="icon-btn sidebar-close-btn"
            style={{ background: "transparent", borderColor: "rgba(255,255,255,0.16)", color: "#fff" }}
            onClick={() => setDrawerOpen(false)}
            aria-label="Close menu"
          >
            <CloseIcon />
          </button>
        </div>

        <nav className="sidebar-scroll">
          {NAV_GROUPS.map((group) => {
            const visibleItems = group.items.filter(
              (item) => !item.ownerOnly || user.is_owner
            );
            if (visibleItems.length === 0) return null;
            return (
              <div key={group.title} className="nav-group">
                <div className="nav-group-label">
                  {lang === "hi" ? group.titleHi : group.title}
                </div>
                {visibleItems.map((item) => {
                  const isActive =
                    item.href === "/"
                      ? pathname === "/"
                      : pathname === item.href || pathname.startsWith(item.href + "/");
                  return (
                    <Link
                      key={item.id}
                      href={item.href}
                      className={`nav-link ${isActive ? "active" : ""}`}
                    >
                      <span className="nav-link-left">
                        <span className="nav-link-text">
                          {lang === "hi" ? item.labelHi : item.label}
                        </span>
                      </span>
                      {!item.live && <span className="nav-pill">{item.milestone}</span>}
                    </Link>
                  );
                })}
              </div>
            );
          })}
        </nav>
      </aside>

      <div className="main-area">
        <header className="topbar">
          <div className="topbar-left">
            <button
              type="button"
              className="icon-btn mobile-menu-btn"
              onClick={() => setDrawerOpen(true)}
              aria-label="Open navigation menu"
            >
              <MenuIcon />
            </button>
            <span className="topbar-title">
              {user.display_name} · <span className="muted">{user.role_name}</span>
            </span>
          </div>

          <div className="topbar-right">
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={toggleLang}
              aria-label="Switch language"
            >
              {lang === "en" ? "हिंदी" : "EN"}
            </button>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={toggleTheme}
              aria-label="Toggle color theme"
            >
              {theme === "light" ? "Dark" : "Light"}
            </button>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={handleLogout}
            >
              {lang === "hi" ? "लॉग आउट" : "Sign out"}
            </button>
          </div>
        </header>

        <main className="content">{children}</main>
      </div>
    </div>
  );
}
