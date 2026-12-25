/**
 * Budgets (docs/ARCHITECTURE.md §8 GET and PUT /budgets, §10, step 9b decision D): everyone sees each category's
 * effective limit for a month and where it comes from (§4: this month's limit, the limit of every month, or a share of
 * the income); only a manager changes one. The server checks the role again (§5).
 */
import { useEffect, useState, type FormEvent } from "react";

import { ApiError, getBudgets, MESSAGES, setBudget, type BudgetSource, type BudgetsReply, type Currency } from "../api/client";
import { useProfile } from "../components/AppLayout";
import Dialog, { DialogButtons } from "../components/Dialog";
import Field from "../components/Field";
import FormError from "../components/FormError";
import { CURRENCY_NAMES, formatMoney } from "../components/format";
import Page, { Card, Loading, LoadError } from "../components/Page";

export const SOURCE_NAMES: Record<BudgetSource, string> = {
  month: "لهذا الشهر",
  recurring: "كل شهر",
  income_percent: "نسبة من الدخل",
};

/** The Arabic text of a failed request. */
function message(error: unknown): string {
  return error instanceof ApiError ? error.message : MESSAGES.unexpected;
}

/** The form to change one category's limit: for every month or this month only, in a chosen currency (PUT /budgets). */
function LimitDialog({ category, month, currency, current, onDone, onClose }: {
  category: string; month: string; currency: Currency; current: number; onDone: () => void; onClose: () => void;
}) {
  const [amount, setAmount] = useState(String(current));
  const [scope, setScope] = useState<"recurring" | "month">("recurring");
  const [chosen, setChosen] = useState<Currency>(currency);
  const [failure, setFailure] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const value = Number(amount);
    if (amount.trim() === "" || !(value >= 0)) {
      setFailure("الحد لازم يكون رقماً، صفر أو أكثر.");
      return;
    }
    setBusy(true);
    setFailure("");
    try {
      await setBudget({ category, amount: value, currency: chosen, ...(scope === "month" ? { month } : {}) });
      onDone();
    } catch (error) {
      setFailure(message(error));
      setBusy(false);
    }
  }

  return (
    <Dialog title={`حد ${category}`} onClose={onClose}>
      <form onSubmit={submit} noValidate>
        <FormError message={failure} />
        <Field label="الحد الشهري" type="number" inputMode="decimal" min={0} dir="ltr" value={amount}
          onChange={(e) => setAmount(e.target.value)} />
        <Field label="العملة">
          {(id) => (
            <select id={id} className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2" value={chosen}
              onChange={(e) => setChosen(e.target.value as Currency)}>
              {Object.entries(CURRENCY_NAMES).map(([code, name]) => <option key={code} value={code}>{name}</option>)}
            </select>
          )}
        </Field>
        <fieldset className="mb-2">
          <legend className="mb-1 text-sm font-semibold text-slate-700">يطبّق على</legend>
          <label className="me-4 text-sm">
            <input type="radio" name="scope" checked={scope === "recurring"} onChange={() => setScope("recurring")} /> كل شهر
          </label>
          <label className="text-sm">
            <input type="radio" name="scope" checked={scope === "month"} onChange={() => setScope("month")} /> هالشهر بس
            (<bdi dir="ltr">{month}</bdi>)
          </label>
        </fieldset>
        <DialogButtons confirm="حفظ" submit busy={busy} onCancel={onClose} />
      </form>
    </Dialog>
  );
}

/**
 * The budgets of a month: every category's effective limit and its source; a manager gets a change button on each row,
 * a member reads only.
 */
export default function BudgetsPage() {
  const { profile } = useProfile();
  const manager = profile?.member.role === "manager";
  const [month, setMonth] = useState("");
  const [data, setData] = useState<BudgetsReply | null>(null);
  const [failure, setFailure] = useState("");
  const [editing, setEditing] = useState<{ category: string; limit: number } | null>(null);
  const [version, setVersion] = useState(0);

  useEffect(() => {
    let active = true;
    setFailure("");
    getBudgets(month || undefined)
      .then((found) => {
        if (!active) return;
        setData(found);
        if (!month) setMonth(found.month);
      })
      .catch((error) => active && setFailure(message(error)));
    return () => {
      active = false;
    };
  }, [month, version]);

  const picker = (
    <label className="flex items-center gap-2 text-sm">
      الشهر
      <input type="month" dir="ltr" value={month} onChange={(e) => e.target.value && setMonth(e.target.value)}
        className="rounded-lg border border-slate-300 px-2 py-1" aria-label="الشهر" />
    </label>
  );

  return (
    <Page title="الميزانيات" actions={picker}
      note={manager ? "الحد بلا قيمة محددة هو نسبة الفئة من دخل العائلة." : "مسؤول العائلة بس فيه يغيّر الحدود."}>
      {failure ? <LoadError message={failure} /> : !data ? <Loading /> : (
        <Card className="overflow-x-auto p-0">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-slate-600">
              <tr>
                <th className="px-3 py-2 text-start font-semibold">الفئة</th>
                <th className="px-3 py-2 text-start font-semibold">الحد</th>
                <th className="px-3 py-2 text-start font-semibold">المصدر</th>
                {manager && <th className="px-3 py-2"><span className="sr-only">تعديل</span></th>}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {data.budgets.map((row) => (
                <tr key={row.category}>
                  <td className="px-3 py-2 font-semibold">{row.category}</td>
                  <td className="whitespace-nowrap px-3 py-2">{formatMoney(row.limit, data.currency)}</td>
                  <td className="px-3 py-2 text-slate-600">{SOURCE_NAMES[row.source]}</td>
                  {manager && (
                    <td className="px-3 py-2 text-end">
                      <button type="button" onClick={() => setEditing(row)} aria-label={`تعديل حد ${row.category}`}
                        className="rounded-lg px-2 py-1 text-teal-700 hover:bg-teal-50">تعديل</button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
      {editing && data && (
        <LimitDialog category={editing.category} month={data.month} currency={data.currency} current={editing.limit}
          onClose={() => setEditing(null)} onDone={() => { setEditing(null); setVersion((v) => v + 1); }} />
      )}
    </Page>
  );
}
