export interface DayOption {
  key: string;
  jalali: string;
  label: string;
}

/** Gregorian Date -> Jalali date string "YYYY-MM-DD" (Latin digits, for the API). */
export function toJalaliDateString(date: Date): string {
  const parts = new Intl.DateTimeFormat("en-u-ca-persian", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(date);
  const get = (type: string) => parts.find((p) => p.type === type)?.value ?? "";
  return `${get("year")}-${get("month")}-${get("day")}`;
}

/** Gregorian Date -> Persian label such as "شنبه ۱ دی". */
export function toJalaliLabel(date: Date): string {
  return new Intl.DateTimeFormat("fa-IR-u-ca-persian", {
    weekday: "long",
    day: "numeric",
    month: "long",
  }).format(date);
}

/** Next N open days (Friday is the clinic weekend and is skipped). */
export function nextDays(count = 14): DayOption[] {
  const result: DayOption[] = [];
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  let offset = 0;
  while (result.length < count && offset < count + 7) {
    const d = new Date(today);
    d.setDate(today.getDate() + offset);
    offset += 1;
    if (d.getDay() === 5) continue; // Friday closed
    result.push({
      key: d.toISOString(),
      jalali: toJalaliDateString(d),
      label: toJalaliLabel(d),
    });
  }
  return result;
}
