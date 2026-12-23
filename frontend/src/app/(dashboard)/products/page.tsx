"use client";

import React, { useCallback, useEffect, useState } from "react";
import { apiRequest, ApiError } from "@/lib/api";

interface ProductRow {
  id: number;
  sku: string;
  name: string;
  product_type: string;
  price_stars: number;
  currency: string;
  is_subscription_30d: boolean;
  stock_quantity: number | null;
  unused_codes: number;
  status: string;
}

export default function ProductsPage() {
  const [products, setProducts] = useState<ProductRow[]>([]);
  const [sku, setSku] = useState("");
  const [name, setName] = useState("");
  const [productType, setProductType] = useState("single_file");
  const [priceStars, setPriceStars] = useState(50);
  const [isSub30d, setIsSub30d] = useState(false);
  const [protectContent, setProtectContent] = useState(true);
  const [codesInput, setCodesInput] = useState("");
  const [codeProductId, setCodeProductId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    try { setProducts(await apiRequest<ProductRow[]>("/shop/products")); }
    catch (err) { setError(err instanceof ApiError ? err.message : "Failed to load products"); }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null); setNotice(null);
    try {
      await apiRequest("/shop/products", {
        method: "POST",
        body: JSON.stringify({
          sku, name, product_type: productType, price_stars: Number(priceStars),
          is_subscription_30d: isSub30d, protect_content: protectContent,
        }),
      });
      setSku(""); setName("");
      setNotice("Product created in Stars (XTR).");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not create product");
    }
  };

  const handleAddCodes = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!codeProductId) return;
    const codes = codesInput.split("\n").map((c) => c.trim()).filter(Boolean);
    const res = await apiRequest<{ added: number }>(`/shop/products/${codeProductId}/codes`, {
      method: "POST",
      body: JSON.stringify({ codes }),
    });
    setCodesInput(""); setCodeProductId(null);
    setNotice(`Added ${res.added} unique redeem codes.`);
    await load();
  };

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1 className="page-title">Products &amp; Categories ({products.length})</h1>
          <p className="page-desc">Sell PDFs, bundles, unique one-time redeem codes, course access, or private channel invites in Telegram Stars (XTR).</p>
        </div>
      </div>
      {error && <div className="alert alert-error">{error}</div>}
      {notice && <div className="alert alert-ok">{notice}</div>}

      <section className="panel">
        <form onSubmit={handleCreate} className="stack">
          <div className="form-grid cols-2">
            <input className="input mono" required placeholder="SKU (e.g. POLITY-PDF-01)" value={sku} onChange={(e) => setSku(e.target.value)} />
            <input className="input" required placeholder="Product name" value={name} onChange={(e) => setName(e.target.value)} />
            <select className="select" value={productType} onChange={(e) => setProductType(e.target.value)}>
              <option value="single_file">Single digital file</option>
              <option value="file_bundle">File bundle</option>
              <option value="redeem_code">One-time redeem code</option>
              <option value="course_access">Course access</option>
              <option value="test_series_access">Test-series access</option>
              <option value="channel_access">Private channel/group access</option>
              <option value="manual">Manual fulfilment</option>
            </select>
            <input type="number" min={0} className="input" placeholder="Price in Stars (XTR)" value={priceStars} onChange={(e) => setPriceStars(Number(e.target.value))} />
          </div>
          <div className="row">
            <label className="checkbox-row"><input type="checkbox" checked={isSub30d} onChange={(e) => setIsSub30d(e.target.checked)} /> 30-day Stars subscription (max 10,000 XTR)</label>
            <label className="checkbox-row"><input type="checkbox" checked={protectContent} onChange={(e) => setProtectContent(e.target.checked)} /> protect_content</label>
          </div>
          <div><button type="submit" className="btn btn-primary">Add product</button></div>
        </form>
      </section>

      {codeProductId !== null && (
        <form onSubmit={handleAddCodes} className="panel stack">
          <h2 className="panel-title">Add unique redeem codes (one per line)</h2>
          <textarea className="textarea mono" required value={codesInput} onChange={(e) => setCodesInput(e.target.value)} placeholder={"CODE-001\nCODE-002"} />
          <div className="row">
            <button type="submit" className="btn btn-primary btn-sm">Save codes</button>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => setCodeProductId(null)}>Cancel</button>
          </div>
        </form>
      )}

      <section className="panel">
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Product / SKU</th><th>Type</th><th>Price</th><th>Stock / Codes</th><th>Action</th></tr></thead>
            <tbody>
              {products.map((p) => (
                <tr key={p.id}>
                  <td><strong>{p.name}</strong><div className="muted mono">{p.sku}</div></td>
                  <td><span className="badge badge-neutral">{p.product_type}</span></td>
                  <td><strong>{p.price_stars} ⭐ XTR</strong>{p.is_subscription_30d ? " / 30d" : ""}</td>
                  <td>{p.product_type === "redeem_code" ? `${p.unused_codes} codes left` : (p.stock_quantity ?? "Unlimited")}</td>
                  <td>
                    {p.product_type === "redeem_code" && (
                      <button type="button" className="btn btn-secondary btn-sm" onClick={() => setCodeProductId(p.id)}>Add codes</button>
                    )}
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
