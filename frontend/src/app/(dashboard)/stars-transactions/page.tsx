"use client";

import React, { useCallback, useEffect, useState } from "react";
import { apiRequest, ApiError } from "@/lib/api";

interface TxRow {
  id: number;
  order_id: number;
  telegram_user_id: number;
  currency: string;
  amount_stars: number;
  telegram_payment_charge_id: string;
  status: string;
  created_at: string;
}

export default function StarsTransactionsPage() {
  const [txs, setTxs] = useState<TxRow[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    try { setTxs(await apiRequest<TxRow[]>("/shop/transactions")); }
    catch (err) { setError(err instanceof ApiError ? err.message : "Failed to load transactions"); }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const handleRefund = async (tx: TxRow) => {
    const reason = window.prompt(`Reason for refunding ${tx.amount_stars} Stars (XTR) to user ${tx.telegram_user_id}:`);
    if (!reason || reason.trim().length < 3) return;
    if (!window.confirm(`CONFIRM REFUND: Issue official Telegram Stars refund of ${tx.amount_stars} XTR and revoke access entitlements?`)) return;
    setError(null);
    try {
      await apiRequest(`/shop/transactions/${tx.id}/refund`, {
        method: "POST",
        body: JSON.stringify({ reason: reason.trim(), confirmed: true }),
      });
      setNotice(`Refund recorded for transaction #${tx.id}.`);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Refund failed");
    }
  };

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">Stars (XTR) Transactions &amp; Refunds</h1>
          <p className="page-desc">Append-only verified Stars ledger. Refunds require explicit confirmation and revoke active entitlements.</p>
        </div>
      </div>
      {error && <div className="alert alert-error">{error}</div>}
      {notice && <div className="alert alert-ok">{notice}</div>}

      <section className="panel">
        {txs.length === 0 ? (
          <div className="empty-state"><h3>No transactions yet</h3><p>Transactions appear strictly after Telegram confirms successful_payment.</p></div>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Charge ID</th><th>Buyer</th><th>Amount</th><th>Status</th><th>Action</th></tr></thead>
              <tbody>
                {txs.map((t) => (
                  <tr key={t.id}>
                    <td className="mono">{t.telegram_payment_charge_id}</td>
                    <td className="mono">{t.telegram_user_id}</td>
                    <td><strong>{t.amount_stars} ⭐ {t.currency}</strong></td>
                    <td><span className={`badge ${t.status === "succeeded" ? "badge-ok" : "badge-danger"}`}>{t.status}</span></td>
                    <td>
                      {t.status === "succeeded" && (
                        <button type="button" className="btn btn-danger btn-sm" onClick={() => handleRefund(t)}>Refund</button>
                      )}
                    </td>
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
