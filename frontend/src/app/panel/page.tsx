"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { apiGet, apiPost } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { AdminStats, Appointment, Paginated } from "@/lib/types";
import { statusLabel } from "@/lib/format";

interface ActionDef {
  key: string;
  label: string;
}

function actionsFor(status: string): ActionDef[] {
  if (status === "PENDING") {
    return [
      { key: "confirm", label: "تایید" },
      { key: "reject", label: "رد" },
      { key: "cancel", label: "لغو" },
    ];
  }
  if (status === "CONFIRMED") {
    return [
      { key: "complete", label: "انجام شد" },
      { key: "no-show", label: "عدم حضور" },
      { key: "cancel", label: "لغو" },
    ];
  }
  return [];
}

export default function PanelPage() {
  const { user, loading: authLoading } = useAuth();
  const [stats, setStats] = useState<AdminStats | null>(null);
  const [appointments, setAppointments] = useState<Appointment[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);

  const isAdmin = !!user?.is_staff;
  const isOwner = user?.role === "owner";
  const canUsePanel = isAdmin || isOwner;

  const load = useCallback(async () => {
    if (!user || !canUsePanel) return;
    setLoading(true);
    setError(null);
    try {
      const listPath = isAdmin ? "/admin/appointments/" : "/appointments/";
      const tasks: Promise<unknown>[] = [
        apiGet<Paginated<Appointment>>(listPath).then((d) => setAppointments(d.results)),
      ];
      if (isAdmin) {
        tasks.push(apiGet<AdminStats>("/admin/stats/").then((s) => setStats(s)));
      }
      await Promise.all(tasks);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "خطا در دریافت اطلاعات پنل.");
    } finally {
      setLoading(false);
    }
  }, [user, canUsePanel, isAdmin]);

  useEffect(() => {
    load();
  }, [load]);

  const runAction = async (appt: Appointment, action: string) => {
    setBusyId(appt.id);
    setMessage(null);
    setError(null);
    try {
      await apiPost(`/appointments/${appt.id}/${action}/`, {});
      setMessage("وضعیت نوبت به‌روزرسانی شد.");
      await load();
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "عملیات ناموفق بود.");
    } finally {
      setBusyId(null);
    }
  };

  if (authLoading) return <p className="muted">در حال بارگذاری...</p>;
  if (!user) {
    return (
      <div className="card empty">
        <p>برای ورود به پنل ابتدا وارد شوید.</p>
        <Link href="/login?next=/panel" className="btn btn-primary">
          ورود
        </Link>
      </div>
    );
  }
  if (!canUsePanel) {
    return <div className="card empty">دسترسی غیرمجاز است.</div>;
  }

  return (
    <div>
      <h1 className="page-title">پنل کلینیک</h1>
      {message && <div className="alert alert-success">{message}</div>}
      {error && <div className="alert alert-error">{error}</div>}

      {isAdmin && stats && (
        <div className="grid grid-3" style={{ marginBottom: 20 }}>
          <div className="card stat">
            <div className="num">{stats.appointments_today}</div>
            <div className="muted">نوبت‌های امروز</div>
          </div>
          <div className="card stat">
            <div className="num">{stats.appointments_by_status.PENDING ?? 0}</div>
            <div className="muted">در انتظار پرداخت</div>
          </div>
          <div className="card stat">
            <div className="num">{stats.appointments_by_status.CONFIRMED ?? 0}</div>
            <div className="muted">تاییدشده</div>
          </div>
          <div className="card stat">
            <div className="num">{stats.appointments_by_status.COMPLETED ?? 0}</div>
            <div className="muted">انجام‌شده</div>
          </div>
          <div className="card stat">
            <div className="num">{stats.appointments_by_status.CANCELLED ?? 0}</div>
            <div className="muted">لغوشده</div>
          </div>
          <div className="card stat">
            <div className="num">{stats.appointments_by_status.NO_SHOW ?? 0}</div>
            <div className="muted">عدم حضور</div>
          </div>
        </div>
      )}

      <h2 className="page-title">نوبت‌ها</h2>
      {loading ? (
        <p className="muted">در حال بارگذاری...</p>
      ) : appointments.length === 0 ? (
        <div className="card empty">نوبتی وجود ندارد.</div>
      ) : (
        <div className="card" style={{ overflowX: "auto" }}>
          <table>
            <thead>
              <tr>
                <th>شناسه</th>
                <th>زمان</th>
                <th>وضعیت</th>
                <th>عملیات</th>
              </tr>
            </thead>
            <tbody>
              {appointments.map((a) => (
                <tr key={a.id}>
                  <td>
                    <Link href={`/appointments/${a.id}`} style={{ color: "var(--primary)" }}>
                      #{a.id}
                    </Link>
                  </td>
                  <td>{a.start_time_jalali}</td>
                  <td>
                    <span className="badge">{statusLabel(a.status)}</span>
                  </td>
                  <td>
                    <div className="actions">
                      {actionsFor(a.status).map((act) => (
                        <button
                          key={act.key}
                          type="button"
                          className="btn btn-ghost"
                          disabled={busyId === a.id}
                          onClick={() => runAction(a, act.key)}
                        >
                          {act.label}
                        </button>
                      ))}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
