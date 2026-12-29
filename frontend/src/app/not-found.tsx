import Link from "next/link";

export default function NotFound() {
  return (
    <div className="card empty">
      <h1 className="page-title">صفحه پیدا نشد</h1>
      <p className="muted">صفحه‌ای که دنبال آن هستید وجود ندارد.</p>
      <Link href="/" className="btn btn-primary">
        بازگشت به خانه
      </Link>
    </div>
  );
}
