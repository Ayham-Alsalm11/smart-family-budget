/** الصفحات التي خلف تسجيل الدخول (docs/ARCHITECTURE.md §10): بلا رمز دخول يذهب العضو إلى صفحة الدخول. */
import { Navigate, Outlet } from "react-router";

import { getToken } from "./session";

/** يعرض المسارات الداخلية إذا كان رمز الدخول محفوظاً، وإلا يحوّل إلى /login (ويستبدل سجل التصفح). */
export default function RequireAuth() {
  return getToken() ? <Outlet /> : <Navigate to="/login" replace />;
}
