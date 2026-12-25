/**
 * Savings goals (docs/ARCHITECTURE.md §7.2, §8 GET, POST and DELETE /goals, §10, step 9b decision E): everyone sees
 * each goal's progress as the server computes it (saved, remaining, needed each month, months left, on track,
 * reached); only a manager creates a goal or cancels one, and a cancelled goal stays listed (nothing is deleted).
 * The deadline is written as the server accepts it: YYYY-MM (the last day of that month) or YYYY-MM-DD.
 */
import { useEffect, useState, type FormEvent } from "react";

import { ApiError, cancelGoal, createGoal, getGoals, MESSAGES, type Currency, type Goal } from "../api/client";
import { useProfile } from "../components/AppLayout";
import DateText from "../components/DateText";
import Dialog, { DialogButtons } from "../components/Dialog";
import Field from "../components/Field";
import FormError from "../components/FormError";
import { CURRENCY_NAMES, formatAmount, formatMoney } from "../components/format";
import Page, { Card, Loading, LoadError } from "../components/Page";
import SubmitButton from "../components/SubmitButton";

const DEADLINE = /^\d{4}-\d{2}(-\d{2})?$/;
const STATUS = { active: "نشط", done: "منتهٍ", cancelled: "ملغى" } as const;

/** The Arabic text of a failed request. */
function message(error: unknown): string {
  return error instanceof ApiError ? error.message : MESSAGES.unexpected;
}

/** The new-goal form of a manager: checks the name, a positive target and the deadline format, then POST /goals. */
function NewGoalForm({ currency, onDone }: { currency: Currency; onDone: () => void }) {
  const [form, setForm] = useState({ name: "", target: "", deadline: "", currency });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [failure, setFailure] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const target = Number(form.target);
    const found: Record<string, string> = {};
    if (!form.name.trim()) found.name = "اكتب اسم الهدف.";
    if (!(target > 0)) found.target = "المبلغ لازم يكون أكبر من صفر.";
    if (!DEADLINE.test(form.deadline.trim())) found.deadline = "اكتب الموعد بالشكل 2027-03 أو 2027-03-31.";
    setErrors(found);
    setFailure("");
    if (Object.keys(found).length) return;
    setBusy(true);
    try {
      await createGoal({ name: form.name.trim(), target_amount: target, deadline: form.deadline.trim(),
                         currency: form.currency });
      setForm({ name: "", target: "", deadline: "", currency });
      onDone();
    } catch (error) {
      setFailure(message(error));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="mb-4">
      <h2 className="mb-3 font-semibold">هدف جديد</h2>
      <form onSubmit={submit} noValidate>
        <FormError message={failure} />
        <div className="grid gap-x-3 sm:grid-cols-2">
          <Field label="اسم الهدف" value={form.name} error={errors.name} maxLength={100}
            onChange={(e) => setForm({ ...form, name: e.target.value })} />
          <Field label="المبلغ المستهدف" type="number" inputMode="decimal" min={0} dir="ltr" value={form.target}
            error={errors.target} onChange={(e) => setForm({ ...form, target: e.target.value })} />
          <Field label="العملة">
            {(id) => (
              <select id={id} className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2" value={form.currency}
                onChange={(e) => setForm({ ...form, currency: e.target.value as Currency })}>
                {Object.entries(CURRENCY_NAMES).map(([code, name]) => <option key={code} value={code}>{name}</option>)}
              </select>
            )}
          </Field>
          <Field label="الموعد (YYYY-MM أو YYYY-MM-DD)" dir="ltr" placeholder="2027-03" value={form.deadline}
            error={errors.deadline} onChange={(e) => setForm({ ...form, deadline: e.target.value })} />
        </div>
        <div className="sm:w-48"><SubmitButton busy={busy} label="أنشئ الهدف" /></div>
      </form>
    </Card>
  );
}

/** One goal with its progress as the server computed it; a manager gets a cancel button on an active goal. */
function GoalCard({ goal, manager, onCancel }: { goal: Goal; manager: boolean; onCancel: () => void }) {
  const share = goal.target > 0 ? Math.min(100, (goal.saved / goal.target) * 100) : 0;
  const active = goal.status === "active";
  return (
    <Card className={active ? "" : "opacity-70"}>
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-lg font-bold">{goal.name}</h2>
        <span className={`rounded-full px-2 py-0.5 text-xs ${active ? "bg-teal-100 text-teal-800" : "bg-slate-100 text-slate-600"}`}>
          {STATUS[goal.status]}
        </span>
        {goal.reached && <span className="rounded-full bg-green-100 px-2 py-0.5 text-xs text-green-800">تحقق ✅</span>}
        {active && !goal.reached && (
          <span className={`rounded-full px-2 py-0.5 text-xs ${goal.on_track ? "bg-green-50 text-green-800" : "bg-amber-50 text-amber-900"}`}>
            {goal.on_track ? "على المسار" : "متأخر عن المسار"}
          </span>
        )}
        {manager && active && (
          <button type="button" onClick={onCancel} aria-label={`إلغاء هدف ${goal.name}`}
            className="ms-auto rounded-lg px-2 py-1 text-sm text-red-700 hover:bg-red-50">إلغاء الهدف</button>
        )}
      </div>
      <div className="mt-2 h-2 overflow-hidden rounded-full bg-slate-100" role="progressbar" aria-label={goal.name}
        aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(share)}>
        <div className={`h-full ${goal.reached ? "bg-green-600" : "bg-teal-600"}`} style={{ width: `${share}%` }} />
      </div>
      <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-1 text-sm sm:grid-cols-3">
        <div><dt className="text-slate-500">المدّخر</dt><dd>{formatAmount(goal.saved)} من {formatMoney(goal.target, goal.currency)}</dd></div>
        <div><dt className="text-slate-500">الباقي</dt><dd>{formatMoney(goal.remaining, goal.currency)}</dd></div>
        <div><dt className="text-slate-500">المطلوب كل شهر</dt>
          <dd>{goal.required_per_month === null ? "فات الموعد" : formatMoney(goal.required_per_month, goal.currency)}</dd></div>
        <div><dt className="text-slate-500">الأشهر الباقية</dt><dd>{goal.months_left}</dd></div>
        <div><dt className="text-slate-500">الموعد</dt><dd><DateText value={goal.deadline} /></dd></div>
      </dl>
    </Card>
  );
}

/** The goals list, the new-goal form for a manager, and the cancel question (DELETE /goals/{id}). */
export default function GoalsPage() {
  const { profile } = useProfile();
  const manager = profile?.member.role === "manager";
  const [goals, setGoals] = useState<Goal[] | null>(null);
  const [failure, setFailure] = useState("");
  const [cancelling, setCancelling] = useState<Goal | null>(null);
  const [cancelFailure, setCancelFailure] = useState("");
  const [busy, setBusy] = useState(false);
  const [version, setVersion] = useState(0);

  useEffect(() => {
    let active = true;
    getGoals()
      .then((found) => active && setGoals(found))
      .catch((error) => active && setFailure(message(error)));
    return () => {
      active = false;
    };
  }, [version]);

  async function confirmCancel() {
    if (!cancelling) return;
    setBusy(true);
    setCancelFailure("");
    try {
      await cancelGoal(cancelling.id);
      setCancelling(null);
      setVersion((v) => v + 1);
    } catch (error) {
      setCancelFailure(message(error));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Page title="أهداف الادخار" note={manager ? "المصاريف تحت «ادخار» بتنحسب للهدف. إذا في هدف نشط واحد، بتنضاف إله لحالها."
      : "مسؤول العائلة بس فيه ينشئ هدف أو يلغيه. المصاريف تحت «ادخار» بتنحسب للهدف."}>
      {manager && profile && <NewGoalForm currency={profile.family.base_currency} onDone={() => setVersion((v) => v + 1)} />}
      {failure ? <LoadError message={failure} /> : !goals ? <Loading /> : goals.length === 0 ? (
        <Card className="text-center text-sm text-slate-500">ما في أهداف بعد.</Card>
      ) : (
        <div className="space-y-3">
          {goals.map((goal) => (
            <GoalCard key={goal.id} goal={goal} manager={manager} onCancel={() => { setCancelFailure(""); setCancelling(goal); }} />
          ))}
        </div>
      )}
      {cancelling && (
        <Dialog title="بدك تلغي هالهدف؟" role="alertdialog" onClose={() => setCancelling(null)}>
          <FormError message={cancelFailure} />
          <p className="text-slate-700">{cancelling.name}: ما رح ينحذف شي، والمصاريف المسجّلة إله بتضل.</p>
          <DialogButtons confirm="ألغِ الهدف" cancel="رجوع" danger busy={busy} onConfirm={confirmCancel}
            onCancel={() => setCancelling(null)} />
        </Dialog>
      )}
    </Page>
  );
}
