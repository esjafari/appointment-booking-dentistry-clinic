"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { apiGet } from "@/lib/api";
import type { Category, Paginated, Service } from "@/lib/types";
import { formatPrice } from "@/lib/format";

export default function ServicesPage() {
  const [categories, setCategories] = useState<Category[]>([]);
  const [services, setServices] = useState<Service[]>([]);
  const [activeCategory, setActiveCategory] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiGet<Paginated<Category>>("/categories/", false)
      .then((d) => setCategories(d.results))
      .catch(() => {
        // Categories are optional for the list.
      });
  }, []);

  useEffect(() => {
    setLoading(true);
    setError(null);
    const q = activeCategory ? `?category=${activeCategory}` : "";
    apiGet<Paginated<Service>>(`/services/${q}`, false)
      .then((d) => setServices(d.results))
      .catch((e: unknown) => setError(e instanceof Error ? e.message : "خطا در دریافت خدمات."))
      .finally(() => setLoading(false));
  }, [activeCategory]);

  return (
    <div>
      <h1 className="page-title">خدمات</h1>
      <div className="chips">
        <button
          type="button"
          className={`category-chip ${activeCategory === null ? "active" : ""}`}
          onClick={() => setActiveCategory(null)}
        >
          همه
        </button>
        {categories.map((c) => (
          <button
            key={c.id}
            type="button"
            className={`category-chip ${activeCategory === c.id ? "active" : ""}`}
            onClick={() => setActiveCategory(c.id)}
          >
            {c.name}
          </button>
        ))}
      </div>

      {loading ? (
        <p className="muted">در حال بارگذاری...</p>
      ) : error ? (
        <div className="alert alert-error">{error}</div>
      ) : services.length === 0 ? (
        <div className="card empty">خدمتی یافت نشد.</div>
      ) : (
        <div className="grid grid-3">
          {services.map((s) => (
            <Link key={s.id} href={`/services/${s.id}`} className="card" style={{ display: "block" }}>
              <div className="row" style={{ marginBottom: 6 }}>
                <strong>{s.name}</strong>
                {s.category_name && <span className="badge">{s.category_name}</span>}
              </div>
              <p className="muted" style={{ fontSize: 14, margin: "0 0 8px" }}>
                {s.description}
              </p>
              <div className="row" style={{ fontSize: 14 }}>
                <span>{formatPrice(s.price)}</span>
                <span className="muted">{s.duration_minutes} دقیقه</span>
              </div>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
