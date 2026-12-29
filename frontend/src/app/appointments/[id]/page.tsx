"use client";

import { useCallback, useEffect, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { apiGet, apiPost } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { Appointment } from "@/lib/types";
import { formatPrice, statusLabel } from "@/lib/format";

export default function AppointmentDetailPage() {
  const params = useParams<{ id: string }>();
  const id = params?.id;
  const { user, loading: authLoading } = useAuth();
  const [appointment, setAppointment] = useState<Appointment | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    if (!id || !user) return;
    setLoading(true);
    setError(null);
    try {
      const data = await apiGet<Appointment>(`/appointments/${id}/`);
      setAppointment(data);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "نوبت پیدا نشد.");
    } finally {
      setLoading(false);
    }
  }, [id, user]);

  useEffect(() => {
    load();
  }, [load]);

  const handlePay = async () => {
    if (!id) return;
    setBusy(true);
    setMessage(null);
    try {
      const updated = await apiPost<Appointment>(`/appointments/${id}/pay/`);
      setAppointment(updated);
      setMessage("پرداخت با موفقیت انجام شد.");
    } catch (e: unknown) {
      setMessage(e instanceof Error ? e.message : "پرداخت ناموفق بود.");
    } finally {
      setBusy(false);
    }
  };

  const handleCancel = async () => {
    if (!id) return;
    setBusy(true);
    setMessage(null);
    try {
      const updated = await apiPost<Appointment>(`/appointments/${id}/cancel/`, {
        cancel_reason: "لغو توسط کاربر",
      });
      setAppointment(updated);
      setMessage("نوبت لغو شد.");
    } catch (e: unknown) {
      setMessage(e instanceof Error ? e.message : "لغو ناموفق بود.");
    } finally {
      setBusy(false);
    }
  };

  if (authLoading) return <p className="muted">در حال بارگذاری...</p>;
  if (!user) {
    return (
      <div className="card empty">
        <p>برای مشاهده این نوبت وارد شوید.</p>
        <Link href={`/login?next=/appointments/${id}`} className="btn btn-primary">
          ورود
        </Link>
      </div>
    );
  }
  if (loading) return <p className="muted">در حال بارگذاری...</p>;
  if (error) return <div className="alert alert-error">{error}</div>;
  if (!appointment) return null;

  const canPay = appointment.status === "PENDING";
  const canCancel = appointment.status === "PENDING" || appointment.status === "CONFIRMED";

  return (
    <div>
      <Link href="/appointments" className="muted" style={{ fontSize: 14 }}>
        ← بازگشت به نوبت‌های من
      </Link>
      <div className="card" style={{ marginTop: 12 }}>
        <div className="row">
          <h1 className="page-title" style={{ margin: 0 }}>
            نوبت #{appointment.id}
          </h1>
          <span className="badge">{statusLabel(appointment.status)}</span>
        </div>

        {message && <div className="alert alert-success">{message}</div>}

        <div style={{ marginTop: 12 }}>
          <div className="row" style={{ padding: "6px 0" }}>
            <span className="muted">زمان</span>
            <span>{appointment.start_time_jalali}</span>
          </div>
          <div className="row" style={{ padding: "6px 0" }}>
            <span className="muted">پایان</span>
            <span>{appointment.end_time_jalali}</span>
          </div>
          <div className="row" style={{ padding: "6px 0" }}>
            <span className="muted">مبلغ</span>
            <span>{formatPrice(appointment.price)}</span>
          </div>
          <div className="row" style={{ padding: "6px 0" }}>
            <span className="muted">مدت</span>
            <span>{appointment.duration_minutes} دقیقه</span>
          </div>
          {appointment.note && (
            <div className="row" style={{ padding: "6px 0" }}>
              <span className="muted">یادداشت</span>
              <span>{appointment.note}</span>
            </div>
          )}
          {appointment.cancel_reason && (
            <div className="row" style={{ padding: "6px 0" }}>
              <span className="muted">دلیل لغو/رد</span>
              <span>{appointment.cancel_reason}</span>
            </div>
          )}
        </div>

        <div className="actions" style={{ marginTop: 16 }}>
          {canPay && (
            <button type="button" className="btn btn-primary" disabled={busy} onClick={handlePay}>
              پرداخت
            </button>
          )}
          {canCancel && (
            <button type="button" className="btn btn-danger" disabled={busy} onClick={handleCancel}>
              لغو نوبت
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
