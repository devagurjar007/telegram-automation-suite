"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { apiRequest, ApiError } from "@/lib/api";

interface ShopSummary {
  currency: string;
  total_products: number;
  total_orders: number;
  paid_orders: number;
  failed_deliveries: number;
  gross_stars: number;
  refunded_stars: number;
  net_stars: number;
}

export default function ShopOverviewPage() {
  const [summary, setSummary] = useState<ShopSummary | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try { setSummary(await apiRequest<ShopSummary>("/shop/summary")); }
    catch (err) { setError(err instanceof ApiError ? err.message : "Failed to load shop summary"); }
  }, []);

  useEffect(() => { void load(); }, [load]);

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">Digital Shop (Telegram Stars — XTR)</h1>
          <p className="page-desc">All digital products use official Telegram Stars (XTR) only. No external payment gateways.</p>
        </div>
        <div className="row">
          <Link href="/products" className="btn btn-primary btn-sm">Manage products</Link>
          <Link href="/orders" className="btn btn-secondary btn-sm">Orders</Link>
          <Link href="/stars-transactions" className="btn btn-secondary btn-sm">Stars ledger</Link>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      <div className="stats-grid">
        <div className="stat-card"><div className="stat-label">Active Products</div><div className="stat-value">{summary?.total_products ?? "—"}</div></div>
        <div className="stat-card"><div className="stat-label">Paid Orders</div><div className="stat-value">{summary ? `${summary.paid_orders}/${summary.total_orders}` : "—"}</div></div>
        <div className="stat-card"><div className="stat-label">Net Stars (XTR)</div><div className="stat-value">{summary?.net_stars ?? "—"}</div><div className="stat-meta">{summary ? `Gross ${summary.gross_stars} · Refunded ${summary.refunded_stars}` : ""}</div></div>
        <div className="stat-card"><div className="stat-label">Failed Deliveries</div><div className="stat-value">{summary?.failed_deliveries ?? "—"}</div><div className="stat-meta">Retryable without re-charging</div></div>
      </div>

      <section className="panel stack">
        <h2 className="panel-title">Official Telegram Stars Rules Enforced</h2>
        <ul className="note-list">
          <li><code>currency</code> is strictly locked to <strong>XTR</strong> with empty <code>provider_token</code> and 1 price item.</li>
          <li><code>pre_checkout_query</code> validates price, currency, user, and stock — never fulfils before verified payment.</li>
          <li>Duplicate <code>telegram_payment_charge_id</code> updates are idempotently ignored.</li>
          <li>Required commands <code>/paysupport</code> and <code>/terms</code> are active in the Working Bot.</li>
          <li>Note: Telegram <code>protect_content</code> blocks forwarding/saving but cannot prevent screenshots or external capture.</li>
        </ul>
      </section>
    </div>
  );
}
