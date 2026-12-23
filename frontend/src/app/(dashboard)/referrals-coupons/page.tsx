"use client";

import React, { useCallback, useEffect, useState } from "react";
import { apiRequest, ApiError } from "@/lib/api";

interface ReferralRow {
  id: number;
  referral_code: string;
  inviter_user_id: number;
  invited_user_id: number;
  status: string;
  reward_note: string;
}
interface CouponRow {
  id: number;
  code: string;
  discount_type: string;
  discount_stars: number;
  max_uses: number | null;
  used_count: number;
  one_per_user: boolean;
  is_enabled: boolean;
  expires_at: string | null;
}

export default function ReferralsCouponsPage() {
  const [referrals, setReferrals] = useState<ReferralRow[]>([]);
  const [coupons, setCoupons] = useState<CouponRow[]>([]);
  const [code, setCode] = useState("");
  const [discountType, setDiscountType] = useState("stars_off");
  const [discountStars, setDiscountStars] = useState(50);
  const [maxUses, setMaxUses] = useState("100");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [refs, cps] = await Promise.all([
        apiRequest<ReferralRow[]>("/referrals"),
        apiRequest<{ coupons: CouponRow[] }>("/coupons"),
      ]);
      setReferrals(refs);
      setCoupons(cps.coupons);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load referrals & coupons");
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const createCoupon = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    try {
      await apiRequest("/coupons", {
        method: "POST",
        body: JSON.stringify({
          code: code.trim().toUpperCase(),
          discount_type: discountType,
          discount_stars: discountType === "stars_off" ? Number(discountStars) : 0,
          max_uses: maxUses ? Number(maxUses) : null,
          one_per_user: true,
          is_enabled: true,
        }),
      });
      setCode("");
      setNotice("Coupon created.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to create coupon");
    }
  };

  const deleteCoupon = async (id: number) => {
    await apiRequest(`/coupons/${id}`, { method: "DELETE" });
    await load();
  };

  const setRefStatus = async (id: number, status: string) => {
    await apiRequest(`/referrals/${id}/status?status=${status}`, { method: "PATCH" });
    await load();
  };

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">Referrals & Coupons</h1>
          <p className="page-desc">Self-referral and duplicate-attribution guards for Telegram start parameters, plus XTR Stars discount coupons.</p>
        </div>
      </div>
      {error && <div className="alert alert-error">{error}</div>}
      {notice && <div className="alert alert-ok">{notice}</div>}

      <section className="panel">
        <h3 style={{ marginBottom: 12 }}>Create Coupon (XTR)</h3>
        <form onSubmit={createCoupon} className="stack">
          <div className="form-grid cols-2">
            <input className="input" required placeholder="Code (e.g. EXAM50)" value={code} onChange={(e) => setCode(e.target.value)} />
            <select className="select" value={discountType} onChange={(e) => setDiscountType(e.target.value)}>
              <option value="stars_off">Fixed Stars (XTR) Off</option>
              <option value="free_access">Free Access</option>
            </select>
            {discountType === "stars_off" && (
              <input type="number" min={1} className="input" placeholder="Stars off" value={discountStars} onChange={(e) => setDiscountStars(Number(e.target.value))} />
            )}
            <input type="number" min={1} className="input" placeholder="Max uses (optional)" value={maxUses} onChange={(e) => setMaxUses(e.target.value)} />
          </div>
          <div><button type="submit" className="btn btn-primary">Create coupon</button></div>
        </form>
      </section>

      <section className="panel">
        <h3 style={{ marginBottom: 12 }}>Active Coupons</h3>
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Code</th><th>Discount</th><th>Usage</th><th>Rules</th><th>Action</th></tr></thead>
            <tbody>
              {coupons.length === 0 ? (
                <tr><td colSpan={5} className="muted">No coupons created yet.</td></tr>
              ) : coupons.map((c) => (
                <tr key={c.id}>
                  <td className="mono"><strong>{c.code}</strong></td>
                  <td>{c.discount_type === "free_access" ? "Free access" : `${c.discount_stars} XTR off`}</td>
                  <td>{c.used_count} / {c.max_uses ?? "∞"}</td>
                  <td>{c.one_per_user ? "1/user" : "multi"} · {c.is_enabled ? "enabled" : "disabled"}</td>
                  <td><button type="button" className="btn btn-danger btn-sm" onClick={() => deleteCoupon(c.id)}>Remove</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="panel">
        <h3 style={{ marginBottom: 12 }}>Referral Attributions</h3>
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Code</th><th>Inviter</th><th>Invited</th><th>Status</th><th>Action</th></tr></thead>
            <tbody>
              {referrals.length === 0 ? (
                <tr><td colSpan={5} className="muted">No referrals recorded yet.</td></tr>
              ) : referrals.map((r) => (
                <tr key={r.id}>
                  <td className="mono">{r.referral_code}</td>
                  <td className="mono">{r.inviter_user_id}</td>
                  <td className="mono">{r.invited_user_id}</td>
                  <td><span className={`badge ${r.status === "rewarded" ? "badge-ok" : "badge-accent"}`}>{r.status}</span></td>
                  <td>
                    <div className="row">
                      {r.status !== "qualified" && <button type="button" className="btn btn-secondary btn-sm" onClick={() => setRefStatus(r.id, "qualified")}>Qualify</button>}
                      {r.status !== "rewarded" && <button type="button" className="btn btn-primary btn-sm" onClick={() => setRefStatus(r.id, "rewarded")}>Mark rewarded</button>}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
