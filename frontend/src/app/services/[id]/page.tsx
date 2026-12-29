"use client";

import { useEffect, useMemo, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import { apiGet, apiPost } from "@/lib/api";
import type { Service, SlotResponse } from "@/lib/types";
import { formatPrice, slotTime } from "@/lib/format";
import { nextDays } from "@/lib/dates";
import { useAuth } from "@/lib/auth";

export default function ServiceDetailPage() {
  const params = useParams<{ id: string }>();
  const id = params?.id;
  const router = useRouter();
  const { user } = useAuth();

  const days = useMemo(() => nextDays(14), []);
  const [service, setService] = useState<Service | null>(null);
  const [selectedDay, setSelectedDay] = useState<string>("");
  const [slots, setSlots] = useState<SlotResponse | null>(null);
  const [loadingService, setLoadingService] = useState(true);
  const [loadingSlots, setLoadingSlots] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [bookingTime, setBookingTime] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    if (!id) return;
    setLoadingService(true);
    apiGet<Service>(`/services/${id}/`, false)
      .then((s) => setService(s))
      .catch((e: unknown) => setError(e instanceof Error ? e.message : "خدمت پیدا نشد."))
      .finally(() => setLoadingService(false));
  }, [id]);

  useEffect(() => {
    if (days.length && !selectedDay) setSelectedDay(days[0].jalali);
  }, [days, selectedDay]);

  useEffect(() => {
    if (!id || !selectedDay) return;
    setLoadingSlots(true);
    setMessage(null);
    apiGet<SlotResponse>(`/services/${id}/slots/?date=${selectedDay}`, false)
      .then((d) => setSlots(d))
      .catch((e: unknown) => setError(e instanceof Error ? e.message : "خطا در دریافت زمان‌های آزاد."))
      .finally(() => setLoadingSlots(false));
  }, [id, selectedDay]);

  const handleBook = async (startTime: string) => {
    if (!user) {
      router.push(`/login?next=/services/${id}`);
      return;
    }
    setBookingTime(startTime);
    setMessage(null);
    try {
      const appt = await apiPost<{ id: number }>("/appointments/", {
        service: Number(id),
        start_time: startTime,
      });
      router.push(`/appointments/${appt.id}`);
    } catch (e: unknown) {
      setMessage(e instanceof Error ? e.message : "رزرو ناموفق بود.");
      setBookingTime(null);
    }
  };

  if (loadingService) return <p className="muted">در حال بارگذاری...</p>;
  if (error && !service) return <div className="alert alert-error">{error}</div>;
  if (!service) return null;

  return (
    <div>
      <Link href="/services" className="muted" style={{ fontSize: 14 }}>
        ← بازگشت به خدمات
      </Link>
      <div className="card" style={{ marginTop: 12 }}>
        <div className="row">
          <h1 className="page-title" style={{ margin: 0 }}>
            {service.name}
          </h1>
          {service.category_name && <span className="badge">{service.category_name}</span>}
        </div>
        <p className="muted">{service.description}</p>
        <div className="row" style={{ borderTop: "1px solid var(--border)", paddingTop: 12 }}>
          <span>{formatPrice(service.price)}</span>
          <span className="muted">{service.duration_minutes} دقیقه</span>
        </div>
      </div>

      <h2 className="page-title" style={{ marginTop: 24 }}>
        انتخاب روز
      </h2>
      <div className="chips">
        {days.map((d) => (
          <button
            key={d.jalali}
            type="button"
            className={`day-chip ${selectedDay === d.jalali ? "active" : ""}`}
            onClick={() => setSelectedDay(d.jalali)}
          >
            {d.label}
          </button>
        ))}
      </div>

      <h2 className="page-title" style={{ marginTop: 16 }}>
        زمان‌های آزاد
      </h2>
      {message && <div className="alert alert-error">{message}</div>}
      {loadingSlots ? (
        <p className="muted">در حال بارگذاری...</p>
      ) : !slots || slots.slots.length === 0 ? (
        <div className="card empty">در این روز زمان آزادی وجود ندارد.</div>
      ) : (
        <div className="slot-grid">
          {slots.slots.map((s) => (
            <button
              key={s.start_time}
              type="button"
              className="slot-btn"
              disabled={bookingTime !== null}
              onClick={() => handleBook(s.start_time)}
            >
              {bookingTime === s.start_time ? "..." : slotTime(s.start_time_jalali)}
            </button>
          ))}
        </div>
      )}
      {!user && (
        <p className="muted" style={{ fontSize: 14, marginTop: 12 }}>
          برای رزرو، ابتدا{" "}
          <Link href={`/login?next=/services/${id}`} style={{ color: "var(--primary)" }}>
            وارد شوید
          </Link>
          .
        </p>
      )}
    </div>
  );
}
