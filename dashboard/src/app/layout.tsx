import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Reza Admin",
  description: "Privacy-first administration dashboard"
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="fa" dir="rtl"><body>{children}</body></html>;
}