/**
 * الإطار بعد الدخول (docs/ARCHITECTURE.md §10): شريط علوي فيه التطبيق والعائلة والعضو ودوره وزر الخروج، والتنقل بين
 * الصفحات (الخطوة 9b، القرار A). تبقى المحادثة الصفحة الأولى. الرابط الذي لا يحق للدور يُخفى (صفحة العائلة عن العضو،
 * §5)، ويبقى الخادم صاحب القرار.
 *
 * يحمّل الإطار الملف الشخصي مرة واحدة ويمرره إلى الصفحات عبر outlet context في الموجّه، فتعرف كل صفحة الدور بلا مكتبة
 * لإدارة الحالة (القرار A في الخطوة 9a). وتحدّثه `reload` بعد تغيير إعدادات العائلة.
 */
import { useCallback, useEffect, useState } from "react";
import { NavLink, Outlet, useNavigate, useOutletContext } from "react-router";

import { getMe, type Profile } from "../api/client";
import { clearToken } from "../auth/session";

/** ما يمرره AppLayout إلى كل صفحة عبر outlet context. */
export interface ProfileContext {
  profile: Profile | null;
  reload: () => void;
}

/** العضو الحالي وعائلته من إطار الصفحة، وnull أثناء التحميل. */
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
 * الإطار بعد الدخول: يحمّل الملف الشخصي (GET /me) مرة واحدة، ويعرض الشريط العلوي والتنقل (صفحة العائلة للمسؤول فقط)،
 * ويعرض الصفحة الحالية ومعها `{ profile, reload }` في outlet context.
 */
export default function AppLayout() {
  const navigate = useNavigate();
  const [profile, setProfile] = useState<Profile | null>(null);

  const reload = useCallback(() => {
    // الفشل هنا إما 401 (يعالجه العميل) أو خادم متوقف، والصفحة نفسها تبلّغ عنه أيضاً.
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
  // إلى أن يُعرف الدور، لا تُعرض إلا الصفحات المتاحة لكل الأدوار.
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
