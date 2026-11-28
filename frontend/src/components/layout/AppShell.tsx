import { useEffect, useRef, useState, type ReactNode } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  Award,
  BookOpen,
  Library,
  ChevronsUpDown,
  FileStack,
  FilePlus2,
  KeyRound,
  LayoutDashboard,
  LogOut,
  Menu,
  UserRound,
  Users,
  X,
  Compass,
} from "lucide-react";
import { loginPathFor, useAuth } from "../../lib/auth";
import { cn } from "../../lib/cn";
import { Avatar } from "../ui/Layout";
import { Brand } from "./Brand";

interface NavItem { to: string; label: string; icon: ReactNode; end?: boolean }

const STUDENT_NAV: { heading?: string; items: NavItem[] }[] = [
  {
    items: [
      { to: "/student", label: "Dashboard", icon: <LayoutDashboard size={16} />, end: true },
      { to: "/student/courses", label: "My courses", icon: <Library size={16} />, end: true },
      { to: "/student/courses/explore", label: "Explore courses", icon: <Compass size={16} /> },
      { to: "/student/assignments", label: "Assignments", icon: <BookOpen size={16} /> },
      { to: "/student/submissions", label: "My submissions", icon: <FileStack size={16} /> },
      { to: "/student/grades", label: "Grades", icon: <Award size={16} /> },
    ],
  },
  {
    heading: "Account",
    items: [
      { to: "/student/profile", label: "Profile", icon: <UserRound size={16} /> },
      { to: "/student/password", label: "Password", icon: <KeyRound size={16} /> },
    ],
  },
];

const TEACHER_NAV: { heading?: string; items: NavItem[] }[] = [
  {
    items: [
      { to: "/teacher", label: "Dashboard", icon: <LayoutDashboard size={16} />, end: true },
      { to: "/teacher/courses", label: "Courses", icon: <Library size={16} /> },
      { to: "/teacher/assignments", label: "Assignments", icon: <BookOpen size={16} /> },
      { to: "/teacher/submissions", label: "Submissions", icon: <FileStack size={16} /> },
      { to: "/teacher/students", label: "Students", icon: <Users size={16} /> },
    ],
  },
  {
    heading: "Account",
    items: [
      { to: "/teacher/profile", label: "Profile", icon: <UserRound size={16} /> },
      { to: "/teacher/password", label: "Password", icon: <KeyRound size={16} /> },
    ],
  },
];

function NavGroups({ groups, onNavigate }: { groups: typeof STUDENT_NAV; onNavigate?: () => void }) {
  return (
    <nav className="space-y-5">
      {groups.map((g, i) => (
        <div key={i}>
          {g.heading && <p className="mb-1 px-2 text-2xs font-semibold uppercase tracking-wider text-ink-3">{g.heading}</p>}
          <ul className="space-y-0.5">
            {g.items.map((it) => (
              <li key={it.to}>
                <NavLink
                  to={it.to}
                  end={it.end}
                  onClick={onNavigate}
                  className={({ isActive }) =>
                    cn(
                      "flex h-8 items-center gap-2.5 rounded px-2 text-base transition-colors",
                      isActive ? "bg-surface font-medium text-ink shadow-xs ring-1 ring-line" : "text-ink-2 hover:bg-subtle hover:text-ink",
                    )
                  }
                >
                  <span className="text-ink-3">{it.icon}</span>
                  {it.label}
                </NavLink>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </nav>
  );
}

function UserMenu() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false);
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", esc);
    };
  }, [open]);

  if (!user) return null;
  const base = user.role === "teacher" ? "/teacher" : "/student";

  const signOut = async () => {
    setOpen(false);
    const role = user.role;
    await logout();
    navigate(loginPathFor(role), { replace: true, state: { signedOut: true } });
  };

  return (
    <div ref={ref} className="relative">
      <button
        onClick={() => setOpen((o) => !o)}
        aria-haspopup="menu"
        aria-expanded={open}
        className="flex w-full items-center gap-2.5 rounded p-1.5 text-left hover:bg-subtle"
      >
        <Avatar name={user.full_name} size={30} />
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm font-medium text-ink">{user.full_name}</span>
          <span className="block truncate text-xs capitalize text-ink-3">{user.role}</span>
        </span>
        <ChevronsUpDown size={14} className="text-ink-3" />
      </button>
      {open && (
        <div role="menu" className="absolute bottom-full left-0 right-0 mb-1 overflow-hidden rounded-lg border border-line bg-surface py-1 shadow-pop">
          <p className="truncate px-3 py-1.5 text-xs text-ink-3">{user.email}</p>
          <button role="menuitem" onClick={() => { setOpen(false); navigate(`${base}/profile`); }} className="flex w-full items-center gap-2 px-3 py-1.5 text-sm hover:bg-subtle">
            <UserRound size={14} className="text-ink-3" /> Profile
          </button>
          <div className="my-1 border-t border-line" />
          <button role="menuitem" onClick={signOut} className="flex w-full items-center gap-2 px-3 py-1.5 text-sm text-danger hover:bg-danger-soft">
            <LogOut size={14} /> Sign out
          </button>
        </div>
      )}
    </div>
  );
}

export function AppShell() {
  const { user } = useAuth();
  const [drawer, setDrawer] = useState(false);
  const location = useLocation();
  const groups = user?.role === "teacher" ? TEACHER_NAV : STUDENT_NAV;
  const home = user?.role === "teacher" ? "/teacher" : "/student";

  useEffect(() => {
    setDrawer(false);
    window.scrollTo(0, 0);
  }, [location.pathname]);

  const sidebar = (
    <div className="flex h-full flex-col">
      <div className="flex h-14 items-center justify-between px-4">
        <Brand to={home} />
        <button className="text-ink-3 lg:hidden" onClick={() => setDrawer(false)} aria-label="Close menu">
          <X size={18} />
        </button>
      </div>
      {user?.role === "teacher" && (
        <div className="px-3 pb-3 pt-1">
          <NavLink
            to="/teacher/assignments/new"
            className="flex h-8 items-center justify-center gap-1.5 rounded bg-accent text-sm font-medium text-white shadow-xs hover:bg-accent-hover"
          >
            <FilePlus2 size={15} /> New assignment
          </NavLink>
        </div>
      )}
      <div className="flex-1 overflow-y-auto px-3 py-2">
        <NavGroups groups={groups} onNavigate={() => setDrawer(false)} />
      </div>
      <div className="border-t border-line p-2">
        <UserMenu />
      </div>
    </div>
  );

  return (
    <div className="min-h-screen">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-60 border-r border-line bg-canvas lg:block">{sidebar}</aside>

      {drawer && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-ink/30" onClick={() => setDrawer(false)} />
          <aside className="absolute inset-y-0 left-0 w-72 max-w-[85%] border-r border-line bg-canvas shadow-pop">{sidebar}</aside>
        </div>
      )}

      <div className="lg:pl-60">
        <header className="sticky top-0 z-20 flex h-14 items-center gap-3 border-b border-line bg-canvas/95 px-4 backdrop-blur lg:hidden">
          <button onClick={() => setDrawer(true)} className="-ml-1 rounded p-1.5 text-ink-2 hover:bg-subtle" aria-label="Open menu">
            <Menu size={20} />
          </button>
          <Brand to={home} />
        </header>
        <main className="mx-auto w-full max-w-[1120px] px-4 py-6 sm:px-6 lg:px-10 lg:py-9">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
