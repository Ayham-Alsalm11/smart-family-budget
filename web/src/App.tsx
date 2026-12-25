/**
 * The routes of the web interface (docs/ARCHITECTURE.md §10). The account pages are public; everything else needs
 * the token, and the chat stays the first page (step 9b, decision A). When the client sees a session end (401), it
 * calls the handler set here, which opens the login page.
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

// The dashboard carries Recharts, the largest library here: loaded only when it is opened, so the chat starts fast.
const DashboardPage = lazy(() => import("./pages/DashboardPage"));

/**
 * The route table. Public: /login, /register, /join. Behind RequireAuth and inside AppLayout: chat, expenses, budgets,
 * goals, family and dashboard. Any other address goes to /chat. Registers the 401 handler of the API client so that an
 * expired session opens the login page.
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
