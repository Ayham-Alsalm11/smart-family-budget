/**
 * The expenses table (docs/ARCHITECTURE.md §8 GET /expenses, PATCH and DELETE /expenses/{id}, §10, step 9b
 * decision C): filters the path really supports (a period or a month, a category, and a member for a manager), an
 * edit in a small form, and a deletion confirmed inside the page ("بدك تحذف هالمصروف؟", as the agent asks).
 *
 * The server decides what each member sees (§5): a member gets their own expenses only, so the page offers no member
 * filter to them. Expenses are added in the chat on purpose; the note above the table says so. The direct edits here
 * are a person's own act on a row they chose, so they need no pending action (§6.5).
 */
import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router";

import {
  ApiError, deleteExpense, getExpenses, getMembers, MESSAGES, updateExpense, type Currency, type Expense,
  type ExpenseChanges, type ExpenseFilters, type Member,
} from "../api/client";
import { useProfile } from "../components/AppLayout";
import { CATEGORIES } from "../components/categories";
import DateText from "../components/DateText";
import Dialog, { DialogButtons } from "../components/Dialog";
import Field from "../components/Field";
import FormError from "../components/FormError";
import { CURRENCY_NAMES, currencyName, formatAmount, formatMoney } from "../components/format";
import Page, { Card, Loading, LoadError } from "../components/Page";

const PAGE_SIZE = 50;
const PERIODS = [
  { value: "this_month", label: "هالشهر" },
  { value: "last_month", label: "الشهر الماضي" },
  { value: "last_3_months", label: "آخر 3 أشهر" },
  { value: "this_year", label: "هالسنة" },
  { value: "month", label: "شهر محدد" },
  { value: "", label: "كل المصاريف" },
];

const SELECT = "w-full rounded-xl border border-slate-300 bg-white px-3 py-2";

/** The Arabic text of a failed request. */
function message(error: unknown): string {
  return error instanceof ApiError ? error.message : MESSAGES.unexpected;
}

/**
 * The edit form of one expense: sends only the fields that changed (PATCH), then hands the updated expense to `onDone`.
 */
function EditDialog({ expense, onDone, onClose }: { expense: Expense; onDone: (e: Expense) => void; onClose: () => void }) {
  const [form, setForm] = useState({ amount: String(expense.amount), category: expense.category,
                                     currency: expense.currency, date: expense.expense_date,
                                     description: expense.description });
  const [failure, setFailure] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const amount = Number(form.amount);
    if (!(amount > 0)) {
      setFailure("المبلغ لازم يكون رقماً أكبر من صفر.");
      return;
    }
    // Only what changed is sent, so an unchanged amount keeps its stored rate (§4).
    const changes: ExpenseChanges = {};
    if (amount !== expense.amount) changes.amount = amount;
    if (form.category !== expense.category) changes.category = form.category;
    if (form.currency !== expense.currency) changes.currency = form.currency;
    if (form.date !== expense.expense_date) changes.date = form.date;
    if (form.description !== expense.description) changes.description = form.description;
    if (!Object.keys(changes).length) {
      onClose();
      return;
    }
    setBusy(true);
    setFailure("");
    try {
      onDone(await updateExpense(expense.id, changes));
    } catch (error) {
      setFailure(message(error));
      setBusy(false);
    }
  }

  return (
    <Dialog title="تعديل المصروف" onClose={onClose}>
      <form onSubmit={submit} noValidate>
        <FormError message={failure} />
        <Field label="المبلغ" type="number" inputMode="decimal" min={0} dir="ltr" value={form.amount}
          onChange={(e) => setForm({ ...form, amount: e.target.value })} />
        <Field label="الفئة">
          {(id) => (
            <select id={id} className={SELECT} value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })}>
              {CATEGORIES.map((name) => <option key={name}>{name}</option>)}
            </select>
          )}
        </Field>
        <Field label="العملة">
          {(id) => (
            <select id={id} className={SELECT} value={form.currency}
              onChange={(e) => setForm({ ...form, currency: e.target.value as Currency })}>
              {Object.entries(CURRENCY_NAMES).map(([code, name]) => <option key={code} value={code}>{name}</option>)}
            </select>
          )}
        </Field>
        <Field label="التاريخ" type="date" dir="ltr" value={form.date} onChange={(e) => setForm({ ...form, date: e.target.value })} />
        <Field label="الوصف" value={form.description} maxLength={255}
          onChange={(e) => setForm({ ...form, description: e.target.value })} />
        <DialogButtons confirm="حفظ" submit busy={busy} onCancel={onClose} />
      </form>
    </Dialog>
  );
}

/** The deletion question for one expense: DELETE on "احذف", then `onDone`; a refusal is shown in the dialog. */
function DeleteDialog({ expense, onDone, onClose }: { expense: Expense; onDone: () => void; onClose: () => void }) {
  const [failure, setFailure] = useState("");
  const [busy, setBusy] = useState(false);

  async function remove() {
    setBusy(true);
    setFailure("");
    try {
      await deleteExpense(expense.id);
      onDone();
    } catch (error) {
      setFailure(message(error));
      setBusy(false);
    }
  }

  return (
    <Dialog title="بدك تحذف هالمصروف؟" onClose={onClose} role="alertdialog">
      <FormError message={failure} />
      <p className="text-slate-700">
        {formatMoney(expense.amount, expense.currency)} · {expense.category}
        {expense.description && ` · ${expense.description}`} · <DateText value={expense.expense_date} />
      </p>
      <DialogButtons confirm="احذف" danger busy={busy} onConfirm={remove} onCancel={onClose} />
    </Dialog>
  );
}

/**
 * The expenses table: filters (a period or a month, a category, and a member for a manager), pages of PAGE_SIZE with
 * "more", and the edit and delete dialogs of a row.
 */
export default function ExpensesPage() {
  const { profile } = useProfile();
  const manager = profile?.member.role === "manager";
  const [period, setPeriod] = useState("this_month");
  const [month, setMonth] = useState("");
  const [category, setCategory] = useState("");
  const [member, setMember] = useState("");
  const [members, setMembers] = useState<Member[]>([]);
  const [rows, setRows] = useState<Expense[] | null>(null);
  const [more, setMore] = useState(false);
  const [failure, setFailure] = useState("");
  const [editing, setEditing] = useState<Expense | null>(null);
  const [deleting, setDeleting] = useState<Expense | null>(null);

  useEffect(() => {
    if (manager) getMembers().then(setMembers).catch(() => setMembers([]));
  }, [manager]);

  function filters(offset: number): ExpenseFilters {
    return { period: period === "month" ? month || undefined : period || undefined, category: category || undefined,
             member: manager ? member || undefined : undefined, limit: PAGE_SIZE, offset };
  }

  useEffect(() => {
    if (!profile || (period === "month" && !month)) return;
    let active = true;
    setRows(null);
    setFailure("");
    getExpenses(filters(0))
      .then((found) => {
        if (!active) return;
        setRows(found.expenses);
        setMore(found.expenses.length === PAGE_SIZE);
      })
      .catch((error) => active && setFailure(message(error)));
    return () => {
      active = false;
    };
    // `filters` reads exactly these values.
  }, [profile, period, month, category, member]);

  async function loadMore() {
    try {
      const found = await getExpenses(filters(rows?.length ?? 0));
      setRows([...(rows ?? []), ...found.expenses]);
      setMore(found.expenses.length === PAGE_SIZE);
    } catch (error) {
      setFailure(message(error));
    }
  }

  const names = new Map(members.map((m) => [m.id, m.name]));
  return (
    <Page title="المصاريف" note={
      <>لإضافة مصروف اكتبه في <Link to="/chat" className="font-semibold text-teal-700">المحادثة</Link>، وميزان بيسجّله. هون بتعدّل وبتحذف.</>
    }>
      <Card className="mb-4">
        <div className="grid gap-3 sm:grid-cols-4">
          <label className="text-sm font-semibold text-slate-700">
            الفترة
            <select className={`${SELECT} mt-1 font-normal`} value={period} onChange={(e) => setPeriod(e.target.value)}>
              {PERIODS.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}
            </select>
          </label>
          {period === "month" && (
            <label className="text-sm font-semibold text-slate-700">
              الشهر
              <input type="month" dir="ltr" className={`${SELECT} mt-1 font-normal`} value={month}
                onChange={(e) => setMonth(e.target.value)} />
            </label>
          )}
          <label className="text-sm font-semibold text-slate-700">
            الفئة
            <select className={`${SELECT} mt-1 font-normal`} value={category} onChange={(e) => setCategory(e.target.value)}>
              <option value="">كل الفئات</option>
              {CATEGORIES.map((name) => <option key={name}>{name}</option>)}
            </select>
          </label>
          {manager && (
            <label className="text-sm font-semibold text-slate-700">
              العضو
              <select className={`${SELECT} mt-1 font-normal`} value={member} onChange={(e) => setMember(e.target.value)}>
                <option value="">كل العائلة</option>
                {members.map((m) => <option key={m.id} value={String(m.id)}>{m.name}</option>)}
              </select>
            </label>
          )}
        </div>
      </Card>

      {failure && <LoadError message={failure} />}
      {!failure && (rows === null ? (period === "month" && !month ? <p className="text-sm text-slate-500">اختر شهراً.</p> : <Loading />) : (
        rows.length === 0 ? (
          <Card className="text-center text-sm text-slate-500">ما في مصاريف بهالفلاتر.</Card>
        ) : (
          <Card className="overflow-x-auto p-0">
            <table className="w-full min-w-[36rem] text-sm">
              <thead className="bg-slate-50 text-slate-600">
                <tr>
                  <th className="px-3 py-2 text-start font-semibold">التاريخ</th>
                  <th className="px-3 py-2 text-start font-semibold">الفئة</th>
                  <th className="px-3 py-2 text-start font-semibold">الوصف</th>
                  <th className="px-3 py-2 text-start font-semibold">المبلغ</th>
                  {manager && <th className="px-3 py-2 text-start font-semibold">العضو</th>}
                  <th className="px-3 py-2"><span className="sr-only">إجراءات</span></th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {rows.map((row) => (
                  <tr key={row.id}>
                    <td className="whitespace-nowrap px-3 py-2"><DateText value={row.expense_date} /></td>
                    <td className="px-3 py-2">{row.category}</td>
                    <td className="px-3 py-2 text-slate-600">{row.description}</td>
                    <td className="whitespace-nowrap px-3 py-2">
                      {formatAmount(row.amount)} {currencyName(row.currency)}
                    </td>
                    {manager && <td className="px-3 py-2">{names.get(row.member_id) ?? `#${row.member_id}`}</td>}
                    <td className="whitespace-nowrap px-3 py-2 text-end">
                      <button type="button" onClick={() => setEditing(row)} className="rounded-lg px-2 py-1 text-teal-700 hover:bg-teal-50"
                        aria-label={`تعديل ${row.category} ${formatAmount(row.amount)}`}>تعديل</button>
                      <button type="button" onClick={() => setDeleting(row)} className="rounded-lg px-2 py-1 text-red-700 hover:bg-red-50"
                        aria-label={`حذف ${row.category} ${formatAmount(row.amount)}`}>حذف</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {more && (
              <div className="border-t border-slate-100 p-3 text-center">
                <button type="button" onClick={loadMore} className="font-semibold text-teal-700">عرض المزيد</button>
              </div>
            )}
          </Card>
        )
      ))}

      {editing && (
        <EditDialog expense={editing} onClose={() => setEditing(null)} onDone={(changed) => {
          setRows((current) => current?.map((row) => (row.id === changed.id ? changed : row)) ?? null);
          setEditing(null);
        }} />
      )}
      {deleting && (
        <DeleteDialog expense={deleting} onClose={() => setDeleting(null)} onDone={() => {
          setRows((current) => current?.filter((row) => row.id !== deleting.id) ?? null);
          setDeleting(null);
        }} />
      )}
    </Page>
  );
}
