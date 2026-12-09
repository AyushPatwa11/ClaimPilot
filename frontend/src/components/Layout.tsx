import { ReactNode, useEffect, useRef, useState } from "react";
import { Link, NavLink, useLocation } from "react-router-dom";
import { ExternalLink, Menu, Moon, Plane, Sun, X } from "lucide-react";
import { useTheme } from "../theme";
import { useAuth } from "../auth";

const LINKS = [
  ["Product", "/#how"], ["Features", "/#features"], ["Data", "/#data"], ["Safety", "/#safety"], ["News", "/#news"],
] as const;

function ThemeToggle() {
  const { theme, toggle } = useTheme();
  const isDark = theme === "dark";
  return (
    <button
      onClick={toggle}
      aria-label={`Switch to ${isDark ? "light" : "dark"} theme`}
      aria-pressed={isDark}
      title={`Switch to ${isDark ? "light" : "dark"} theme`}
      className="grid h-9 w-9 place-items-center rounded-lg border border-slate-500 hover:bg-slate-100 dark:border-slate-500 dark:hover:bg-white/10"
    >
      {isDark ? <Sun size={16} /> : <Moon size={16} />}
    </button>
  );
}

export function Layout({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const { pathname, hash } = useLocation();
  const { user, logout } = useAuth();
  const menuButtonRef = useRef<HTMLButtonElement>(null);
  const mainRef = useRef<HTMLElement>(null);
  const previousPathname = useRef(pathname);
  const routeTitle = pathname === "/"
    ? "Home"
    : pathname === "/auth"
      ? "Account"
      : pathname === "/dashboard"
        ? "Dashboard"
        : pathname === "/new"
          ? "New case"
          : pathname.startsWith("/cases/")
            ? "Case details"
            : "Page not found";

  useEffect(() => { setOpen(false); }, [pathname, hash]);
  useEffect(() => {
    if (!open) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        menuButtonRef.current?.focus();
      }
    };
    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [open]);
  useEffect(() => {
    const behavior = window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
    if (hash) setTimeout(() => document.querySelector(hash)?.scrollIntoView({ behavior }), 50);
    else window.scrollTo({ top: 0, behavior });
  }, [pathname, hash]);
  useEffect(() => {
    document.title = `${routeTitle} | ClaimPilot`;
    if (previousPathname.current !== pathname) {
      previousPathname.current = pathname;
      requestAnimationFrame(() => mainRef.current?.focus({ preventScroll: true }));
    }
  }, [pathname, routeTitle]);

  return (
    <div className="min-h-screen font-sans">
      <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/85 backdrop-blur dark:border-white/10 dark:bg-navy/85">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-4">
          <Link to="/" className="flex items-center gap-2 text-lg font-bold">
            <span className="grid h-8 w-8 place-items-center rounded-lg bg-gradient-to-br from-brand to-violet text-white"><Plane size={16} /></span>
            ClaimPilot
          </Link>
          <nav aria-label="Primary" className="hidden items-center gap-1 text-sm font-medium md:flex">
            {LINKS.map(([l, to]) => <Link key={l} to={to} className="rounded-lg px-3 py-2 hover:bg-slate-100 dark:hover:bg-white/10">{l}</Link>)}
            <NavLink to="/dashboard" className="rounded-lg px-3 py-2 hover:bg-slate-100 dark:hover:bg-white/10">Dashboard</NavLink>
            {user ? (
              <button onClick={logout} className="rounded-lg px-3 py-2 hover:bg-slate-100 dark:hover:bg-white/10">Sign out</button>
            ) : (
              <NavLink to="/auth" className="rounded-lg px-3 py-2 hover:bg-slate-100 dark:hover:bg-white/10">Sign in</NavLink>
            )}
          </nav>
          <div className="flex items-center gap-2">
            <ThemeToggle />
            {user ? (
              <button onClick={logout} className="btn-ghost hidden sm:inline-flex">Sign out</button>
            ) : (
              <Link to="/auth" className="btn-ghost hidden sm:inline-flex">Sign in</Link>
            )}
            <Link to="/new" className="btn-primary hidden sm:inline-flex">Start a Resolution</Link>
            <button
              ref={menuButtonRef}
              className="grid h-9 w-9 place-items-center rounded-lg border border-slate-500 md:hidden dark:border-slate-500"
              onClick={() => setOpen((isOpen) => !isOpen)}
              aria-label={open ? "Close navigation menu" : "Open navigation menu"}
              aria-expanded={open}
              aria-controls="mobile-primary-navigation"
            >
              {open ? <X size={16} /> : <Menu size={16} />}
            </button>
          </div>
        </div>
        <nav
          id="mobile-primary-navigation"
          aria-label="Mobile primary"
          hidden={!open}
          className="space-y-1 border-t border-slate-200 p-3 md:hidden dark:border-white/10"
        >
            {LINKS.map(([l, to]) => <Link key={l} to={to} className="block rounded-lg px-3 py-2 hover:bg-slate-100 dark:hover:bg-white/10">{l}</Link>)}
            <Link to="/dashboard" className="block rounded-lg px-3 py-2 hover:bg-slate-100 dark:hover:bg-white/10">Dashboard</Link>
            {user ? (
              <button onClick={logout} className="w-full rounded-lg px-3 py-2 text-left hover:bg-slate-100 dark:hover:bg-white/10">Sign out</button>
            ) : (
              <Link to="/auth" className="block rounded-lg px-3 py-2 hover:bg-slate-100 dark:hover:bg-white/10">Sign in</Link>
            )}
            <Link to="/new" className="btn-primary w-full">Start a Resolution</Link>
        </nav>
      </header>
      <main ref={mainRef} tabIndex={-1}>{children}</main>
      <footer className="border-t border-slate-200 bg-white dark:border-white/10 dark:bg-surface">
        <div className="mx-auto grid max-w-6xl gap-8 px-4 py-12 md:grid-cols-4">
          <div className="md:col-span-2">
            <div className="flex items-center gap-2 font-bold"><Plane size={16} className="text-brand" /> ClaimPilot</div>
            <p className="muted mt-3 max-w-md text-sm">
              An AI-assisted case preparation tool for consumer problems. ClaimPilot is not a government service, not a law firm, and cannot guarantee any refund, repair, replacement or legal outcome. The company or the relevant authority decides.
            </p>
          </div>
          <div className="text-sm">
            <div className="font-semibold">Official channels</div>
            <ul className="muted mt-3 space-y-2">
              <li><a className="inline-flex items-center gap-1 hover:text-brand" href="https://consumerhelpline.gov.in" target="_blank" rel="noreferrer">National Consumer Helpline <ExternalLink size={12} /></a></li>
              <li><a className="inline-flex items-center gap-1 hover:text-brand" href="https://e-jagriti.gov.in" target="_blank" rel="noreferrer">e-Jagriti <ExternalLink size={12} /></a></li>
              <li><a className="inline-flex items-center gap-1 hover:text-brand" href="https://cybercrime.gov.in" target="_blank" rel="noreferrer">Report cyber fraud (1930) <ExternalLink size={12} /></a></li>
            </ul>
          </div>
          <div className="text-sm">
            <div className="font-semibold">App</div>
            <ul className="muted mt-3 space-y-2">
              <li><Link to="/new" className="hover:text-brand">New case</Link></li>
              <li><Link to="/dashboard" className="hover:text-brand">Dashboard</Link></li>
              <li><Link to="/#safety" className="hover:text-brand">Scam safety</Link></li>
            </ul>
          </div>
        </div>
        <div className="muted border-t border-slate-200 py-4 text-center text-xs dark:border-white/10">© 2026 ClaimPilot · Statistics on this site are quoted from the linked public sources.</div>
      </footer>
    </div>
  );
}
