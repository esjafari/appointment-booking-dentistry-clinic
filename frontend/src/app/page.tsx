"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { apiGet } from "@/lib/api";
import type { Business, Paginated, Service, WorkingHour } from "@/lib/types";
import { formatClock, formatPrice, weekdayName } from "@/lib/format";

export default function HomePage() {
  const [clinic, setClinic] = useState<Business | null>(null);
  const [services, setServices] = useState<Service[]>([]);
  const [hours, setHours] = useState<WorkingHour[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    (async () => {
      try {
        const businesses = await apiGet<Paginated<Business>>("/businesses/", false);
        const first = businesses.results[0] ?? null;
        setClinic(first);
        if (first) {
          const [svc, wh] = await Promise.all([
            apiGet<Paginated<Service>>(`/services/?business=${first.id}`, false),
            apiGet<{ working_hours: WorkingHour[] }>(
              `/businesses/${first.id}/working-hours/`,
              false
            ),
          ]);
          setServices(svc.results);
          setHours(wh.working_hours);
        }
      } catch (e: unknown) {
        setError(e instanceof Error ? e.message : "خطا در دریافت اطلاعات.");
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  if (loading) return <p className="muted">در حال بارگذاری...</p>;
  if (error) return <div className="alert alert-error">{error}</div>;
  if (!clinic) return <div className="card empty">هنوز کلینیکی ثبت نشده است.</div>;

  return (
    <div>
      <section className="hero">
        <h1>{clinic.name}</h1>
        <p>{clinic.description}</p>
        <p style={{ color: "#e6fffa", marginBottom: 0 }}>
          {clinic.address} — <span dir="ltr" style={{ direction: "ltr", unicodeBidi: "isolate", display: "inline-block" }}>{clinic.phone}</span>
        </p>
      </section>

      <section style={{ marginBottom: 28 }}>
        <h2 className="page-title">خدمات کلینیک</h2>
        {services.length === 0 ? (
          <div className="card empty">خدمتی ثبت نشده است.</div>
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
        <div style={{ marginTop: 14 }}>
          <Link href="/services" className="btn btn-ghost">
            مشاهده همه خدمات
          </Link>
        </div>
      </section>

      <section>
        <h2 className="page-title">ساعات کاری</h2>
        {hours.length === 0 ? (
          <div className="card empty">ساعات کاری ثبت نشده است.</div>
        ) : (
          <div className="card">
            {hours.map((wh, idx) => (
              <div
                key={idx}
                className="row"
                style={{ borderBottom: "1px solid var(--border)", padding: "6px 0" }}
              >
                <span>{weekdayName(wh.weekday)}</span>
                <span className="muted">
                  {formatClock(wh.start_time)} تا {formatClock(wh.end_time)}
                </span>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
