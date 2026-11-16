import type { Metadata } from "next";
import type { ReactNode } from "react";
import { Nav } from "@/components/Nav";
import "./globals.css";

export const metadata: Metadata = {
  title: "PIT departure delays: model results",
  description: "Local dashboard for Team 17's flight-delay models",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body>
        <Nav />
        <main className="mx-auto flex max-w-6xl flex-col gap-6 px-6 py-6">{children}</main>
      </body>
    </html>
  );
}
