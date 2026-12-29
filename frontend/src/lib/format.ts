const PERSIAN_DIGITS = ["۰", "۱", "۲", "۳", "۴", "۵", "۶", "۷", "۸", "۹"];

export function faDigits(input: string | number): string {
  return String(input).replace(/[0-9]/g, (d) => PERSIAN_DIGITS[Number(d)]);
}

export function formatPrice(value: string | number): string {
  const n = Number(value);
  const withSep = Number.isFinite(n) ? n.toLocaleString("en-US") : String(value);
  return `${faDigits(withSep)} تومان`;
}

export const STATUS_LABELS: Record<string, string> = {
  PENDING: "در انتظار پرداخت",
  CONFIRMED: "تاییدشده",
  REJECTED: "ردشده",
  CANCELLED: "لغوشده",
  COMPLETED: "انجام‌شده",
  NO_SHOW: "عدم حضور",
};

export function statusLabel(status: string): string {
  return STATUS_LABELS[status] ?? status;
}

export const WEEKDAYS = ["شنبه", "یک‌شنبه", "دوشنبه", "سه‌شنبه", "چهارشنبه", "پنج‌شنبه", "جمعه"];

export function weekdayName(index: number): string {
  return WEEKDAYS[index] ?? "";
}

/** "09:00:00" -> "۰۹:۰۰" */
export function formatClock(time: string): string {
  const parts = time.split(":");
  return faDigits(`${parts[0]}:${parts[1] ?? "00"}`);
}

/** "1405-10-01 09:00" -> "۰۹:۰۰" */
export function slotTime(jalaliDateTime: string): string {
  const parts = jalaliDateTime.split(" ");
  return faDigits(parts[1] ?? jalaliDateTime);
}
