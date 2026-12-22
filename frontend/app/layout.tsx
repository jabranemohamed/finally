import type { Metadata } from "next";
import "./globals.css";

// Deliberately no `next/font/google`: it fetches the font at build time, which
// makes `npm run build` (and therefore the Docker image build) fail outright on
// any network that cannot reach fonts.googleapis.com. The terminal aesthetic is
// served just as well by the platform monospace stack in globals.css, and the
// build stays self-contained.

export const metadata: Metadata = {
  title: "FinAlly - AI Trading Workstation",
  description:
    "AI-powered trading workstation with live market data and portfolio management",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="dark">
      <body className="antialiased">{children}</body>
    </html>
  );
}
