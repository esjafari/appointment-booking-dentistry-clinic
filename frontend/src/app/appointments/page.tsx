"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { apiGet } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { Appointment, Paginated } from "@/lib/types";
import { formatPrice, statusLabel } from "@/lib/format";

const STATUSES = ["PENDING", "CONFIRMED", "REJECTED", "CANCELLED", "COMPLETED", "NO_SHOW"];

export default function AppointmentsPage() {
  const { user, loading: authLoading } = useAuth();
  const [data, setData] = useState<Paginated<Appointment> | null>(null);
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!user) return;
    setLoading(true);
    setError(null);
    const qs = new URLSearchParams();
    if (status) qs.set("status", status);
    if (page > 1) qs.set("page", String(page));
    const query = qs.toString();
    apiGet<Paginated<Appointment>>(`/appointments/${query ? `?${query}` : ""}`)
      .then((d) => setData(d))
      .catch((e: unknown) => setError(e instanceof Error ? e.message : "خطا در دریافت نوبت‌ها."))
      .finally(() => setLoading(false));
  }, [user, status, page]);

  if (authLoading) return <p className="muted">در حال بارگذاری...</p>;
  if (!user) {
    return (
      <div className="card empty">
        <p>برای مشاهده نوبت‌های خود وارد شوید.</p>
        <Link href="/login?next=/appointments" className="btn btn-primary">
          ورود
        </Link>
      </div>
    );
  }

  return (
    <div>
      <h1 className="page-title">نوبت‌های من</h1>
      <div className="row" style={{ marginBottom: 14 }}>
        <div className="field" style={{ margin: 0, minWidth: 180 }}>
          <label htmlFor="status">وضعیت</label>
          <select
            id="status"
            value={status}
            onChange={(e) => {
              setStatus(e.target.value);
              setPage(1);
            }}
          >
            <option value="">همه</option>
            {STATUSES.map((s) => (
              <option key={s} value={s}>
                {statusLabel(s)}
              </option>
            ))}
          </select>
        </div>
      </div>

      {loading ? (
        <p className="muted">در حال بارگذاری...</p>
      ) : error ? (
        <div className="alert alert-error">{error}</div>
      ) : !data || data.results.length === 0 ? (
        <div className="card empty">نوبتی ثبت نشده است.</div>
      ) : (
        <>
          <div className="list">
            {data.results.map((a) => (
              <Link key={a.id} href={`/appointments/${a.id}`} className="card" style={{ display: "block" }}>
                <div className="row">
                  <div>
                    <strong>نوبت #{a.id}</strong>
                    <div className="muted" style={{ fontSize: 14 }}>
                      {a.start_time_jalali}
                    </div>
                  </div>
                  <div style={{ textAlign: "left" }}>
                    <span className="badge">{statusLabel(a.status)}</span>
                    <div className="muted" style={{ fontSize: 14, marginTop: 4 }}>
                      {formatPrice(a.price)}
                    </div>
                  </div>
                </div>
              </Link>
            ))}
          </div>
          <div className="row" style={{ marginTop: 16 }}>
            <button
              type="button"
              className="btn btn-ghost"
              disabled={!data.previous}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
            >
              قبلی
            </button>
            <span className="muted">صفحه {page}</span>
            <button
              type="button"
              className="btn btn-ghost"
              disabled={!data.next}
              onClick={() => setPage((p) => p + 1)}
            >
              بعدی
            </button>
          </div>
        </>
      )}
    </div>
  );
}
