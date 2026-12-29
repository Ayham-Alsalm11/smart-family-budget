/**
 * مسارات واجهة الويب (docs/ARCHITECTURE.md §10). صفحات الحساب عامة، وكل ما عداها يحتاج إلى رمز الدخول (token)، وتبقى
 * المحادثة الصفحة الأولى (الخطوة 9b، القرار A). عندما يرى العميل أن الجلسة انتهت (401) يستدعي الدالة المضبوطة هنا،
 * فتفتح صفحة الدخول.
 */
import { lazy, Suspense, useEffect } from "react";
import { Navigate, Route, Routes, useNavigate } from "react-router";

import { setUnauthorizedHandler } from "./api/client";
import RequireAuth from "./auth/RequireAuth";
import AppLayout from "./components/AppLayout";
import { Loading } from "./components/Page";
import BudgetsPage from "./pages/BudgetsPage";
import ChatPage from "./pages/ChatPage";
import ExpensesPage from "./pages/ExpensesPage";
import FamilyPage from "./pages/FamilyPage";
import GoalsPage from "./pages/GoalsPage";
import JoinPage from "./pages/JoinPage";
import LoginPage from "./pages/LoginPage";
import RegisterPage from "./pages/RegisterPage";

// تحمل لوحة المعلومات مكتبة Recharts، وهي أكبر مكتبة هنا، فلا تُحمَّل إلا عند فتحها حتى تبدأ المحادثة بسرعة.
const DashboardPage = lazy(() => import("./pages/DashboardPage"));

/**
 * جدول المسارات. العامة: /login و/register و/join. وخلف RequireAuth وداخل AppLayout: المحادثة والمصاريف والميزانيات
 * والأهداف والعائلة ولوحة المعلومات. وأي عنوان آخر يذهب إلى /chat. يسجّل معالج 401 لعميل الـ API، فتفتح الجلسة
 * المنتهية صفحة الدخول.
 */
export default function App() {
  const navigate = useNavigate();

  useEffect(() => {
    setUnauthorizedHandler(() => navigate("/login", { replace: true }));
  }, [navigate]);

  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/register" element={<RegisterPage />} />
      <Route path="/join" element={<JoinPage />} />
      <Route element={<RequireAuth />}>
        <Route element={<AppLayout />}>
          <Route path="/chat" element={<ChatPage />} />
          <Route path="/expenses" element={<ExpensesPage />} />
          <Route path="/budgets" element={<BudgetsPage />} />
          <Route path="/goals" element={<GoalsPage />} />
          <Route path="/family" element={<FamilyPage />} />
          <Route path="/dashboard" element={<Suspense fallback={<Loading />}><DashboardPage /></Suspense>} />
        </Route>
      </Route>
      <Route path="*" element={<Navigate to="/chat" replace />} />
    </Routes>
  );
}
