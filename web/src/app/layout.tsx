import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "IGnews Automator — Cloud News Studio & Admin",
  description: "Automated Hindi & English Instagram News Posts, Auto-Music Reels & Scraper Access Control",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
