/**
 * The month at a glance (docs/ARCHITECTURE.md §8 GET /summary, §10, step 9b decision B): a month picker (the current
 * month first, as the server counts it), income, spent and remaining, the categories against their limits, the budget
 * and trend alerts, and the active savings goals.
 *
 * The bars are teal below 80 % of a limit, amber from 80 %, red from 100 %, the same thresholds as the alerts; a
 * category without a limit has no percentage. The chart is drawn with Recharts and the same numbers are listed beside
 * it, so they can be read without the picture (and by a screen reader).
 */
import { useEffect, useState } from "react";
import { Link } from "react-router";
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { ApiError, getSummary, MESSAGES, type BudgetRow, type Goal, type Summary } from "../api/client";
import AlertBar from "../components/AlertBar";
import DateText from "../components/DateText";
import { currencyName, formatAmount, formatMoney } from "../components/format";
import Page, { Card, Loading, LoadError } from "../components/Page";

const COLOURS = { ok: "#0f766e", warning: "#d97706", over: "#dc2626", none: "#94a3b8", limit: "#e2e8f0" };

/** The colour of a category's bar: no percentage means no limit to compare with. */
export function barColour(row: BudgetRow): string {
  if (row.percent_used === null) return COLOURS.none;
  if (row.percent_used >= 100) return COLOURS.over;
  if (row.percent_used >= 80) return COLOURS.warning;
  return COLOURS.ok;
}

/** One headline number (income, spent or remaining) with its currency; `danger` shows it in red. */
function Figure({ label, value, currency, danger = false }: { label: string; value: number; currency: string;
                                                                 danger?: boolean }) {
  return (
    <Card>
      <p className="text-sm text-slate-500">{label}</p>
      <p className={`mt-1 text-2xl font-bold ${danger ? "text-red-700" : "text-slate-800"}`}>{formatAmount(value)}</p>
      <p className="text-xs text-slate-500">{currencyName(currency)}</p>
    </Card>
  );
}

/** One active goal: saved of target, the deadline, and a progress bar capped at 100 %. */
function GoalProgress({ goal }: { goal: Goal }) {
  const share = goal.target > 0 ? Math.min(100, (goal.saved / goal.target) * 100) : 0;
  return (
    <li className="py-2">
      <div className="flex flex-wrap items-baseline gap-x-2">
        <span className="font-semibold">{goal.name}</span>
        <span className="text-sm text-slate-600">
          {formatAmount(goal.saved)} من {formatMoney(goal.target, goal.currency)}
        </span>
        <span className="ms-auto text-xs text-slate-500">
          الموعد <DateText value={goal.deadline} />
        </span>
      </div>
      <div className="mt-1 h-2 overflow-hidden rounded-full bg-slate-100" role="progressbar" aria-label={goal.name}
        aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(share)}>
        <div className={`h-full ${goal.reached ? "bg-green-600" : "bg-teal-600"}`} style={{ width: `${share}%` }} />
      </div>
    </li>
  );
}

/**
 * The month dashboard: GET /summary for the chosen month (the server's current month first), the three headline
 * numbers, the categories chart with the same numbers listed, the alerts, and the active goals.
 */
export default function DashboardPage() {
  const [month, setMonth] = useState("");
  const [summary, setSummary] = useState<Summary | null>(null);
  const [failure, setFailure] = useState("");

  useEffect(() => {
    let active = true;
    setFailure("");
    getSummary(month || undefined)
      .then((found) => {
        if (!active) return;
        setSummary(found);
        if (!month) setMonth(found.month);
      })
      .catch((error) => active && setFailure(error instanceof ApiError ? error.message : MESSAGES.unexpected));
    return () => {
      active = false;
    };
  }, [month]);

  const picker = (
    <label className="flex items-center gap-2 text-sm">
      الشهر
      <input type="month" dir="ltr" value={month} onChange={(e) => e.target.value && setMonth(e.target.value)}
        className="rounded-lg border border-slate-300 px-2 py-1" aria-label="الشهر" />
    </label>
  );

  if (failure) return <Page title="لوحة الشهر" actions={picker}><LoadError message={failure} /></Page>;
  if (!summary) return <Page title="لوحة الشهر"><Loading /></Page>;

  const shown = summary.categories.filter((row) => row.spent > 0 || row.limit_source !== "income_percent");
  const empty = summary.total === 0;
  return (
    <Page title="لوحة الشهر" actions={picker}>
      <div className="grid gap-3 sm:grid-cols-3">
        <Figure label="الدخل" value={summary.income} currency={summary.currency} />
        <Figure label="المصروف" value={summary.total} currency={summary.currency} />
        <Figure label="الباقي" value={summary.remaining} currency={summary.currency} danger={summary.remaining < 0} />
      </div>

      {(summary.alerts.length > 0 || summary.trend_alerts.length > 0) && (
        <section className="mt-4" aria-label="التنبيهات">
          {summary.alerts.map((alert) => <AlertBar key={alert.category} alert={alert} />)}
          {summary.trend_alerts.map((alert) => (
            <p key={alert.category} role="status" data-status="trend"
              className="mb-2 rounded-xl bg-sky-50 px-3 py-2 text-sm font-semibold text-sky-900 ring-1 ring-sky-200">
              صرف {alert.category} هالشهر أعلى بـ {Math.round(alert.change_percent)}% من المعتاد
            </p>
          ))}
        </section>
      )}

      {empty ? (
        <Card className="mt-4 text-center">
          <p className="font-semibold">ما في مصاريف مسجّلة بهالشهر.</p>
          <p className="mt-1 text-sm text-slate-500">
            سجّل أول مصروف من <Link to="/chat" className="font-semibold text-teal-700">المحادثة</Link>، مثلاً «دفعت 5000 بنزين».
          </p>
        </Card>
      ) : (
        <Card className="mt-4">
          <h2 className="mb-3 font-semibold">الفئات مقابل حدودها</h2>
          <div className="grid gap-4 lg:grid-cols-2">
            <div className="h-80 min-w-0" dir="ltr" aria-hidden="true">
              <ResponsiveContainer width="100%" height="100%" initialDimension={{ width: 480, height: 320 }}>
                <BarChart data={shown} layout="vertical" margin={{ left: 8, right: 8 }}>
                  <CartesianGrid horizontal={false} strokeDasharray="3 3" />
                  <XAxis type="number" reversed tickFormatter={(value: number) => formatAmount(value)} fontSize={11} />
                  <YAxis type="category" dataKey="category" orientation="right" width={110} fontSize={12} />
                  <Tooltip formatter={(value) => formatAmount(Number(value))} />
                  <Bar dataKey="limit" name="الحد" fill={COLOURS.limit} />
                  <Bar dataKey="spent" name="المصروف">
                    {shown.map((row) => <Cell key={row.category} fill={barColour(row)} />)}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
            <ul className="divide-y divide-slate-100 text-sm" aria-label="الفئات">
              {shown.map((row) => (
                <li key={row.category} className="flex items-center gap-2 py-1.5" data-colour={barColour(row)}>
                  <span className="h-3 w-3 shrink-0 rounded-full" style={{ backgroundColor: barColour(row) }} />
                  <span className="font-semibold">{row.category}</span>
                  <span className="ms-auto text-slate-600">
                    {formatAmount(row.spent)} من {formatAmount(row.limit)}
                    {row.percent_used !== null && ` (${Math.round(row.percent_used)}%)`}
                  </span>
                </li>
              ))}
            </ul>
          </div>
          {summary.categories.length > shown.length && (
            <p className="mt-2 text-xs text-slate-500">
              {summary.categories.length - shown.length} فئات بلا مصروف هالشهر وبحدها الافتراضي من الدخل.
            </p>
          )}
        </Card>
      )}

      <Card className="mt-4">
        <h2 className="mb-1 font-semibold">أهداف الادخار</h2>
        {summary.goals.length === 0 ? (
          <p className="text-sm text-slate-500">ما في أهداف نشطة. <Link to="/goals" className="text-teal-700">الأهداف</Link></p>
        ) : (
          <ul className="divide-y divide-slate-100">{summary.goals.map((goal) => <GoalProgress key={goal.id} goal={goal} />)}</ul>
        )}
      </Card>
    </Page>
  );
}
