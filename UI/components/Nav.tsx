"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";

const PAGES = [
  { href: "/", label: "Overview" },
  { href: "/tiers/", label: "Tiers" },
  { href: "/over-time/", label: "Over time" },
  { href: "/explore/", label: "Explore" },
  { href: "/selection/", label: "Selection" },
  { href: "/llm/", label: "LLM" },
];

function ThemeToggle() {
  const [theme, setTheme] = useState<"system" | "light" | "dark">("system");
  useEffect(() => {
    const saved = localStorage.getItem("theme");
    if (saved === "light" || saved === "dark") setTheme(saved);
  }, []);
  useEffect(() => {
    if (theme === "system") {
      document.documentElement.removeAttribute("data-theme");
      localStorage.removeItem("theme");
    } else {
      document.documentElement.setAttribute("data-theme", theme);
      localStorage.setItem("theme", theme);
    }
  }, [theme]);
  const next = { system: "light", light: "dark", dark: "system" } as const;
  return (
    <button
      type="button"
      onClick={() => setTheme(next[theme])}
      className="rounded px-2 py-1 text-xs"
      style={{ border: "1px solid var(--border)", color: "var(--text-secondary)" }}
      aria-label="Change colour theme"
    >
      Theme: {theme}
    </button>
  );
}

export function Nav() {
  const pathname = usePathname();
  const normalized = pathname.endsWith("/") ? pathname : `${pathname}/`;
  return (
    <nav
      className="sticky top-0 z-10 flex flex-wrap items-center gap-x-1 gap-y-2 px-4 py-2 md:px-6 md:py-3"
      style={{ background: "var(--page)", borderBottom: "1px solid var(--border)" }}
    >
      <span className="mr-4 text-sm font-semibold">Is your flight already late?</span>
      {/* Phones: links get their own row and scroll sideways instead of wrapping. */}
      <div className="order-last -mx-1 flex w-full gap-1 overflow-x-auto whitespace-nowrap pr-8 [mask-image:linear-gradient(to_right,black_85%,transparent)] md:order-none md:mx-0 md:w-auto md:pr-0 md:[mask-image:none]"
        style={{ scrollbarWidth: "none" }}
      >
      {/* The team's presentation deck (Astro, ../presentation), built into /presentation/. */}
      <a href="/presentation/" className="rounded px-2.5 py-1 text-sm" style={{ color: "var(--text-secondary)" }}>
        Presentation
      </a>
      {PAGES.map((page) => {
        const active = page.href === "/" ? normalized === "/" : normalized.startsWith(page.href);
        return (
          <Link
            key={page.href}
            href={page.href}
            className="rounded px-2.5 py-1 text-sm"
            style={{
              background: active ? "var(--wash)" : "transparent",
              color: active ? "var(--text-primary)" : "var(--text-secondary)",
              fontWeight: active ? 600 : 400,
            }}
          >
            {page.label}
          </Link>
        );
      })}
      </div>
      <span className="ml-auto">
        <ThemeToggle />
      </span>
    </nav>
  );
}
