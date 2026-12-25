/**
 * The frame after login (docs/ARCHITECTURE.md §10): a top bar with the app, the family, the member, the role and a
 * logout button, and the navigation between the pages (step 9b, decision A). The chat stays the first page. A link the
 * role may not use is hidden (the family page, for a member, §5); the server stays the authority.
 *
 * The layout loads the profile once and hands it to the pages through the router's outlet context, so each page knows
 * the role without a state library (decision A of step 9a); `reload` refreshes it after the family settings change.
 */
import { useCallback, useEffect, useState } from "react";
import { NavLink, Outlet, useNavigate, useOutletContext } from "react-router";

import { getMe, type Profile } from "../api/client";
import { clearToken } from "../auth/session";

/** What AppLayout hands to every page through the outlet context. */
export interface ProfileContext {
  profile: Profile | null;
  reload: () => void;
}

/** The current member and family, from the page's frame; null while they load. */
export function useProfile(): ProfileContext {
  return useOutletContext<ProfileContext>();
}

const PAGES: { to: string; name: string; managerOnly?: boolean }[] = [
  { to: "/chat", name: "المحادثة" },
  { to: "/dashboard", name: "لوحة الشهر" },
  { to: "/expenses", name: "المصاريف" },
  { to: "/budgets", name: "الميزانيات" },
  { to: "/goals", name: "الأهداف" },
  { to: "/family", name: "العائلة", managerOnly: true },
];

/**
 * The frame after login: loads the profile (GET /me) once, shows the top bar and the navigation (the family page for a
 * manager only), and renders the current page with `{ profile, reload }` as its outlet context.
 */
export default function AppLayout() {
  const navigate = useNavigate();
  const [profile, setProfile] = useState<Profile | null>(null);

  const reload = useCallback(() => {
    // A failure here is a 401 (handled by the client) or a server that is down, which the page itself reports too.
    getMe().then(setProfile).catch(() => undefined);
  }, []);

  useEffect(() => {
    let active = true;
    getMe().then((found) => active && setProfile(found)).catch(() => undefined);
    return () => {
      active = false;
    };
  }, []);

  function logout() {
    clearToken();
    navigate("/login", { replace: true });
  }

  const role = profile?.member.role;
  // Until the role is known, only the pages every role has are offered.
  const pages = PAGES.filter((page) => !page.managerOnly || role === "manager");
  return (
    <div className="flex h-dvh flex-col">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center gap-x-3 gap-y-1 px-4 py-3">
          <span className="text-2xl font-bold text-teal-700">ميزان</span>
          {profile && (
            <>
              <span className="text-sm text-slate-500">{profile.family.name}</span>
              <span className="ms-auto text-sm font-semibold">{profile.member.name}</span>
              <span
                className={`rounded-full px-2 py-0.5 text-xs font-semibold ${
                  role === "manager" ? "bg-teal-100 text-teal-800" : "bg-slate-100 text-slate-700"
                }`}
              >
                {role === "manager" ? "مسؤول" : "فرد"}
              </span>
            </>
          )}
          <button
            type="button"
            onClick={logout}
            className={`${profile ? "" : "ms-auto "}rounded-lg px-3 py-1 text-sm text-slate-600 ring-1 ring-slate-300 hover:bg-slate-100`}
          >
            خروج
          </button>
        </div>
        <nav className="mx-auto flex max-w-5xl gap-1 overflow-x-auto px-4 pb-2 text-sm" aria-label="التنقّل">
          {pages.map((page) => (
            <NavLink
              key={page.to}
              to={page.to}
              className={({ isActive }) =>
                `whitespace-nowrap rounded-lg px-3 py-1.5 font-semibold ${isActive ? "bg-teal-700 text-white" : "text-teal-700 hover:bg-teal-50"}`
              }
            >
              {page.name}
            </NavLink>
          ))}
        </nav>
      </header>
      <div className="min-h-0 flex-1 overflow-y-auto">
        <Outlet context={{ profile, reload } satisfies ProfileContext} />
      </div>
    </div>
  );
}
