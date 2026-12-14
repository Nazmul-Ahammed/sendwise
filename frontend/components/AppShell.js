"use client";

import { Activity, ArchiveRestore, ChartNoAxesCombined, GitBranch, LayoutDashboard, ListChecks, LogOut, Mail, Menu, Settings, ShieldCheck, Users, X } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import Logo from "./Logo";
import { getToken, logout } from "../lib/api";

const NAV = [
  {
    section: "Overview",
    items: [
      { href: "/dashboard", label: "Dashboard", icon: "grid" },
      { href: "/campaigns", label: "Sends", icon: "mail" },
    ],
  },
  {
    section: "Automation",
    items: [
      { href: "/audiences", label: "Audiences", icon: "users" },
      { href: "/unsubscribed", label: "Unsubscribed", icon: "shield" },
      { href: "/sequences", label: "Sequences", icon: "flow" },
    ],
  },
  {
    section: "Intelligence",
    items: [
      { href: "/engagement", label: "Live engagement", icon: "target" },
      { href: "/reports", label: "Reports", icon: "chart" },
      { href: "/jobs", label: "Jobs & Activity", icon: "clock" },
    ],
  },
  {
    section: "System",
    items: [
      { href: "/trash", label: "Trash & backup", icon: "archive" },
      { href: "/settings", label: "Settings", icon: "gear" },
    ],
  },
];

const ICONS = {
  grid: LayoutDashboard, mail: Mail, flow: GitBranch, users: Users,
  shield: ShieldCheck, chart: ChartNoAxesCombined, target: Activity,
  clock: ListChecks, gear: Settings, archive: ArchiveRestore,
};

const NAV_LINKS = NAV.flatMap((group) => group.items);

export default function AppShell({ children, active }) {
  const pathname = usePathname();
  const router = useRouter();
  const [user, setUser] = useState(null);
  const [navOpen, setNavOpen] = useState(false);
  const nav = useRef(null);
  const menu = useRef(null);
  const close = useRef(null);

  useEffect(() => {
    if (!getToken()) {
      router.replace("/login");
      return;
    }
    try {
      setUser(JSON.parse(window.localStorage.getItem("sw_user") || "null"));
    } catch {
      setUser(null);
    }
  }, [router]);

  useEffect(() => { setNavOpen(false); }, [pathname]);

  useEffect(() => {
    if (!navOpen) return undefined;
    const opener = menu.current;
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    close.current?.focus();
    function handleKey(event) {
      if (event.key === "Escape") setNavOpen(false);
      if (event.key !== "Tab") return;
      const items = nav.current?.querySelectorAll("button, a[href]");
      if (!items?.length) return;
      const first = items[0], last = items[items.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }
    const desktop = window.matchMedia("(min-width: 1025px)");
    const resize = () => { if (desktop.matches) setNavOpen(false); };
    desktop.addEventListener("change", resize);
    document.addEventListener("keydown", handleKey);
    return () => {
      document.body.style.overflow = previous;
      desktop.removeEventListener("change", resize);
      document.removeEventListener("keydown", handleKey);
      if (!desktop.matches) opener?.focus();
    };
  }, [navOpen]);

  const activeHref = active || pathname;
  const section = NAV_LINKS.find((n) => n.href === activeHref);

  return (
    <div className="app">
      <header className="mobile-bar">
        <button ref={menu} type="button" aria-label="Open navigation"
          aria-controls="workspace-nav" aria-expanded={navOpen}
          onClick={() => setNavOpen(true)}>
          <Menu size={20} aria-hidden="true" />
        </button>
        <div className="mb-brand">Sendwise</div>
        {section && <span className="mobile-section">{section.label}</span>}
      </header>
      <a className="skip-link" href="#workspace-main">Skip to content</a>
      <div className={"scrim" + (navOpen ? " show" : "")}
        onClick={() => setNavOpen(false)} aria-hidden="true" />
      <aside ref={nav} id="workspace-nav" className={"sidebar" + (navOpen ? " open" : "")}
        role={navOpen ? "dialog" : undefined} aria-modal={navOpen || undefined}
        aria-label="Sendwise workspace">
        <div className="side-brand">
          <button ref={close} type="button" className="side-close" aria-label="Close navigation"
            onClick={() => setNavOpen(false)}><X size={19} aria-hidden="true" /></button>
          <Link href="/dashboard" className="workspace-brand" onClick={() => setNavOpen(false)}>
            <Logo size={34} />
            <span className="name">Sendwise</span>
          </Link>
        </div>
        <nav className="nav" aria-label="Main navigation">
          {NAV.map((group) => (
            <div key={group.section}>
              <div className="sec">{group.section}</div>
              {group.items.map((item) => {
                const Icon = ICONS[item.icon];
                return (
                  <Link key={item.href} href={item.href} onClick={() => setNavOpen(false)}
                    className={activeHref === item.href ? "active" : ""}
                    aria-current={activeHref === item.href ? "page" : undefined}>
                    <span className="nav-icon" aria-hidden="true"><Icon size={17} /></span>
                    {item.label}
                  </Link>
                );
              })}
            </div>
          ))}
        </nav>
        <div className="side-foot">
          <div className="user">
            <div className="avatar" aria-hidden="true">{(user?.name || "O").charAt(0).toUpperCase()}</div>
            <div className="nav-account">
              <b>{user?.name || "Operator"}</b>
              {user?.email && <span title={user.email}>{user.email}</span>}
            </div>
          </div>
          <button type="button" className="signout" onClick={logout}><LogOut size={14} aria-hidden="true" /> Sign out</button>
        </div>
      </aside>
      <main id="workspace-main" tabIndex={-1} className="main" inert={navOpen ? "" : undefined}>
        {children}
      </main>
    </div>
  );
}
