import type { Metadata } from "next";
import Link from "next/link";
import { Providers } from "./providers";
import "./globals.css";

export const metadata: Metadata = {
  title: "GetAJob",
  description: "Local job application automation dashboard",
};

const nav = [
  { href: "/dashboard", label: "Dashboard" },
  { href: "/scraper", label: "Scraper" },
  { href: "/jobs", label: "Jobs" },
  { href: "/today", label: "Today" },
  { href: "/companies", label: "Companies" },
  { href: "/contacts", label: "Contacts" },
  { href: "/templates", label: "Templates" },
  { href: "/accounts", label: "Accounts" },
  { href: "/log", label: "Log" },
  { href: "/settings", label: "Settings" },
];

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <Providers>
          <div className="min-h-screen">
            <header className="border-b border-slate-200 bg-white">
              <div className="mx-auto flex max-w-6xl items-center gap-6 px-4 py-3">
                <Link href="/dashboard" className="font-semibold">
                  GetAJob
                </Link>
                <nav className="flex gap-4 text-sm text-slate-600">
                  {nav.map((item) => (
                    <Link key={item.href} href={item.href} className="hover:text-slate-900">
                      {item.label}
                    </Link>
                  ))}
                </nav>
              </div>
            </header>
            <main className="mx-auto max-w-6xl px-4 py-6">{children}</main>
          </div>
        </Providers>
      </body>
    </html>
  );
}
