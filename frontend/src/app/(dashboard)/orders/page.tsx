"use client";

import React, { useCallback, useEffect, useState } from "react";
import { apiRequest, ApiError } from "@/lib/api";

interface OrderRow {
  id: number;
  order_ref: string;
  telegram_user_id: number;
  currency: string;
  total_stars: number;
  payment_status: string;
  fulfilment_status: string;
  delivery_attempts: number;
  delivery_error: string | null;
}

export default function OrdersPage() {
  const [orders, setOrders] = useState<OrderRow[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    try { setOrders(await apiRequest<OrderRow[]>("/shop/orders")); }
    catch (err) { setError(err instanceof ApiError ? err.message : "Failed to load orders"); }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const retry = async (id: number) => {
    setError(null);
    try {
      const res = await apiRequest<{ fulfilment_status: string }>(`/shop/orders/${id}/retry-delivery`, { method: "POST" });
      setNotice(`Delivery retry complete → ${res.fulfilment_status}`);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Retry failed");
    }
  };

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">Orders &amp; Fulfilment ({orders.length})</h1>
          <p className="page-desc">Paid orders whose delivery failed can be safely retried without charging the buyer again.</p>
        </div>
      </div>
      {error && <div className="alert alert-error">{error}</div>}
      {notice && <div className="alert alert-ok">{notice}</div>}

      <section className="panel">
        {orders.length === 0 ? (
          <div className="empty-state"><h3>No orders yet</h3><p>Orders will appear here once buyers initiate Stars (XTR) checkout in your bot.</p></div>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Order</th><th>Buyer ID</th><th>Total</th><th>Payment</th><th>Fulfilment</th><th>Action</th></tr></thead>
              <tbody>
                {orders.map((o) => (
                  <tr key={o.id}>
                    <td className="mono">{o.order_ref}</td>
                    <td className="mono">{o.telegram_user_id}</td>
                    <td><strong>{o.total_stars} ⭐ {o.currency}</strong></td>
                    <td><span className={`badge ${o.payment_status === "paid" ? "badge-ok" : o.payment_status === "refunded" ? "badge-danger" : "badge-warn"}`}>{o.payment_status}</span></td>
                    <td>
                      <span className={`badge ${o.fulfilment_status === "delivered" ? "badge-ok" : o.fulfilment_status === "failed" ? "badge-danger" : "badge-neutral"}`}>{o.fulfilment_status}</span>
                      {o.delivery_error && <div className="muted" style={{ color: "var(--danger)" }}>{o.delivery_error}</div>}
                    </td>
                    <td>
                      {o.payment_status === "paid" && o.fulfilment_status !== "delivered" && (
                        <button type="button" className="btn btn-secondary btn-sm" onClick={() => retry(o.id)}>Retry delivery</button>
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
