"use client";

import React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { findPlannedModuleBySlug } from "@/lib/nav";
import { useApp } from "@/lib/theme";

export default function PlannedModulePage() {
  const params = useParams<{ slug: string }>();
  const { lang } = useApp();
  const item = findPlannedModuleBySlug(params.slug);

  if (!item) {
    return (
      <div className="panel empty-state">
        <h3>Module not found</h3>
        <p>Return to the overview to navigate to an available module.</p>
        <Link href="/" className="btn btn-primary btn-sm">Go to Overview</Link>
      </div>
    );
  }

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">{lang === "hi" ? item.labelHi : item.label}</h1>
          <p className="page-desc">
            Scheduled for <strong>{item.milestone}</strong> · Not built yet — no fake controls shown.
          </p>
        </div>
        <span className="badge badge-neutral">NOT STARTED</span>
      </div>

      <section className="panel stack">
        <p style={{ margin: 0 }}>{item.description}</p>

        {item.tables && item.tables.length > 0 && (
          <div>
            <div className="stat-label" style={{ marginBottom: 8 }}>Planned database tables</div>
            <div className="row">
              {item.tables.map((t) => (
                <span key={t} className="badge badge-accent mono">{t}</span>
              ))}
            </div>
          </div>
        )}

        <div className="row">
          <Link href="/diagnostics" className="btn btn-secondary btn-sm">View milestone roadmap</Link>
          <Link href="/" className="btn btn-primary btn-sm">Back to Overview</Link>
        </div>
      </section>
    </div>
  );
}
