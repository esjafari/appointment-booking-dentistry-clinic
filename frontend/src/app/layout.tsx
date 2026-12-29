import type { Metadata } from "next";
import "./globals.css";
import Providers from "@/components/Providers";
import Navbar from "@/components/Navbar";

export const metadata: Metadata = {
  title: "دنتيست | کلینیک دندانپزشکی",
  description: "سامانه رزرو نوبت کلینیک دندانپزشکی دنتيست",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="fa" dir="rtl">
      <body>
        <Providers>
          <Navbar />
          <main className="container main-content">{children}</main>
          <footer className="site-footer">
            <div className="container">© کلینیک دندانپزشکی دنتيست</div>
          </footer>
        </Providers>
      </body>
    </html>
  );
}
