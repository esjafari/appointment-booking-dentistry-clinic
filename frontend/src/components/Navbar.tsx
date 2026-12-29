"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useAuth } from "@/lib/auth";

export default function Navbar() {
  const { user, logout } = useAuth();
  const pathname = usePathname();
  const router = useRouter();

  const handleLogout = async () => {
    await logout();
    router.push("/");
  };

  const linkClass = (href: string) => (pathname === href ? "nav-link active" : "nav-link");
  const canUsePanel = user && (user.role === "owner" || user.is_staff);

  return (
    <header className="site-header">
      <div className="container header-inner">
        <Link href="/" className="brand">
          دنتيست
        </Link>
        <nav className="nav-links">
          <Link href="/" className={linkClass("/")}>
            خانه
          </Link>
          <Link href="/services" className={linkClass("/services")}>
            خدمات
          </Link>
          {user && (
            <Link href="/appointments" className={linkClass("/appointments")}>
              نوبت‌های من
            </Link>
          )}
          {canUsePanel && (
            <Link href="/panel" className={linkClass("/panel")}>
              پنل کلینیک
            </Link>
          )}
        </nav>
        <div className="nav-auth">
          {user ? (
            <>
              <span className="user-name">{user.full_name || user.email}</span>
              <button type="button" className="btn btn-ghost" onClick={handleLogout}>
                خروج
              </button>
            </>
          ) : (
            <>
              <Link href="/login" className="btn btn-ghost">
                ورود
              </Link>
              <Link href="/register" className="btn btn-primary">
                ثبت‌نام
              </Link>
            </>
          )}
        </div>
      </div>
    </header>
  );
}
