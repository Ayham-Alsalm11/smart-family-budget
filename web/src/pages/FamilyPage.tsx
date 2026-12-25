/**
 * The family, for a manager (docs/ARCHITECTURE.md §5, §8, §10, step 9b decision F): members with their role, a role
 * change and a removal confirmed inside the page; invites created with a role, the code shown large with a copy
 * button, and the open ones listed with a revoke; and the family settings (name, income, base currency, dollar rate).
 *
 * A member never sees the link, and opening the address shows a short note without any request; the server refuses
 * them anyway (§5). The server's 409 text is shown as it is: "the last manager cannot be removed", "the base currency
 * cannot change once there are expenses" (decision F).
 */
import { useCallback, useEffect, useState, type FormEvent } from "react";

import {
  ApiError, changeRole, createInvite, getInvites, getMembers, MESSAGES, removeMember, revokeInvite, updateFamily,
  type Currency, type FamilyChanges, type Invite, type Member, type Role,
} from "../api/client";
import { useProfile } from "../components/AppLayout";
import DateText from "../components/DateText";
import Dialog, { DialogButtons } from "../components/Dialog";
import Field from "../components/Field";
import FormError from "../components/FormError";
import { CURRENCY_NAMES } from "../components/format";
import Page, { Card, Loading, LoadError } from "../components/Page";
import SubmitButton from "../components/SubmitButton";

const ROLE_NAMES: Record<Role, string> = { manager: "مسؤول", member: "فرد" };
const BUTTON = "rounded-lg px-2 py-1 text-sm";

/** The Arabic text of a failed request. */
function message(error: unknown): string {
  return error instanceof ApiError ? error.message : MESSAGES.unexpected;
}

/**
 * The members with their role: a role change, and a removal confirmed in a dialog; `me` marks the logged-in manager as
 * «(إنت)».
 */
function Members({ me }: { me: number }) {
  const [members, setMembers] = useState<Member[] | null>(null);
  const [failure, setFailure] = useState("");
  const [removing, setRemoving] = useState<Member | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    getMembers().then(setMembers).catch((error) => setFailure(message(error)));
  }, []);
  useEffect(load, [load]);

  async function act(action: () => Promise<unknown>) {
    setBusy(true);
    setFailure("");
    try {
      await action();
      setRemoving(null);
      load();
    } catch (error) {
      setFailure(message(error));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <h2 className="mb-2 font-semibold">الأعضاء</h2>
      {failure && !removing && <FormError message={failure} />}
      {!members ? <Loading /> : (
        <ul className="divide-y divide-slate-100">
          {members.map((member) => (
            <li key={member.id} className="flex flex-wrap items-center gap-2 py-2">
              <span className="font-semibold">{member.name}</span>
              <bdi dir="ltr" className="text-xs text-slate-500">{member.username}</bdi>
              <span className={`rounded-full px-2 py-0.5 text-xs ${member.role === "manager" ? "bg-teal-100 text-teal-800" : "bg-slate-100 text-slate-700"}`}>
                {ROLE_NAMES[member.role]}
              </span>
              {member.id === me && <span className="text-xs text-slate-500">(إنت)</span>}
              {!member.is_active ? (
                <span className="ms-auto text-xs text-slate-500">موقوف</span>
              ) : (
                <span className="ms-auto flex gap-1">
                  <button type="button" disabled={busy} className={`${BUTTON} text-teal-700 hover:bg-teal-50`}
                    onClick={() => act(() => changeRole(member.id, member.role === "manager" ? "member" : "manager"))}>
                    {member.role === "manager" ? `اجعل ${member.name} فرداً` : `اجعل ${member.name} مسؤولاً`}
                  </button>
                  <button type="button" disabled={busy} className={`${BUTTON} text-red-700 hover:bg-red-50`}
                    onClick={() => { setFailure(""); setRemoving(member); }} aria-label={`إزالة ${member.name}`}>
                    إزالة
                  </button>
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
      {removing && (
        <Dialog title={`بدك توقف حساب ${removing.name}؟`} role="alertdialog" onClose={() => setRemoving(null)}>
          <FormError message={failure} />
          <p className="text-slate-700">ما رح يقدر يدخل بعد هلق، ومصاريفه بتضل محسوبة باسمه.</p>
          <DialogButtons confirm="أوقف الحساب" cancel="رجوع" danger busy={busy}
            onConfirm={() => act(() => removeMember(removing.id))} onCancel={() => setRemoving(null)} />
        </Dialog>
      )}
    </Card>
  );
}

/** Creating an invite for a role, its code shown large with a copy button, and the open invites with a revoke. */
function Invites() {
  const [invites, setInvites] = useState<Invite[] | null>(null);
  const [role, setRole] = useState<Role>("member");
  const [created, setCreated] = useState<Invite | null>(null);
  const [copied, setCopied] = useState(false);
  const [failure, setFailure] = useState("");

  const load = useCallback(() => {
    getInvites().then(setInvites).catch((error) => setFailure(message(error)));
  }, []);
  useEffect(load, [load]);

  async function create() {
    setFailure("");
    setCopied(false);
    try {
      setCreated(await createInvite(role));
      load();
    } catch (error) {
      setFailure(message(error));
    }
  }

  async function copy(code: string) {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
    } catch {
      setFailure("ما قدرت انسخ الكود، انسخه بإيدك.");
    }
  }

  async function revoke(id: number) {
    setFailure("");
    try {
      await revokeInvite(id);
      if (created?.id === id) setCreated(null);
      load();
    } catch (error) {
      setFailure(message(error));
    }
  }

  return (
    <Card>
      <h2 className="mb-2 font-semibold">الدعوات</h2>
      <FormError message={failure} />
      <div className="flex flex-wrap items-end gap-2">
        <label className="text-sm font-semibold text-slate-700">
          الدور
          <select className="mt-1 block rounded-xl border border-slate-300 bg-white px-3 py-2 font-normal" value={role}
            onChange={(e) => setRole(e.target.value as Role)}>
            <option value="member">فرد</option>
            <option value="manager">مسؤول</option>
          </select>
        </label>
        <button type="button" onClick={create} className="rounded-xl bg-teal-700 px-4 py-2 font-semibold text-white hover:bg-teal-800">
          أنشئ دعوة
        </button>
      </div>
      {created && (
        <div className="mt-3 rounded-xl bg-teal-50 p-4 text-center ring-1 ring-teal-200" aria-label="كود الدعوة الجديد" role="group">
          <p className="text-sm text-slate-600">كود الدعوة ({ROLE_NAMES[created.role]})، صالح لمرة وحدة حتى <DateText value={created.expires_at} /></p>
          <p dir="ltr" className="my-2 select-all text-4xl font-bold tracking-[0.3em] text-teal-800" data-testid="invite-code">
            {created.code}
          </p>
          <button type="button" onClick={() => copy(created.code)} className="rounded-lg px-3 py-1 font-semibold text-teal-800 ring-1 ring-teal-300 hover:bg-white">
            {copied ? "تم النسخ ✅" : "انسخ الكود"}
          </button>
        </div>
      )}
      <h3 className="mt-4 mb-1 text-sm font-semibold text-slate-600">الدعوات المفتوحة</h3>
      {!invites ? <Loading /> : invites.length === 0 ? <p className="text-sm text-slate-500">ما في دعوات مفتوحة.</p> : (
        <ul className="divide-y divide-slate-100 text-sm">
          {invites.map((invite) => (
            <li key={invite.id} className="flex flex-wrap items-center gap-2 py-2">
              <bdi dir="ltr" className="font-semibold tracking-widest">{invite.code}</bdi>
              <span className="text-slate-600">{ROLE_NAMES[invite.role]}</span>
              <span className="text-xs text-slate-500">حتى <DateText value={invite.expires_at} /></span>
              <button type="button" onClick={() => revoke(invite.id)} aria-label={`ألغِ الدعوة ${invite.code}`}
                className={`${BUTTON} ms-auto text-red-700 hover:bg-red-50`}>إلغاء الدعوة</button>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

/** The family settings form: sends only the changed fields (PUT /family), then reloads the profile. */
function Settings() {
  const { profile, reload } = useProfile();
  const family = profile!.family;
  const [form, setForm] = useState({ name: family.name, income: String(family.monthly_income),
                                     currency: family.base_currency, rate: family.usd_rate === null ? "" : String(family.usd_rate) });
  const [failure, setFailure] = useState("");
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const changes: FamilyChanges = {};
    if (form.name.trim() !== family.name) changes.name = form.name.trim();
    if (Number(form.income) !== family.monthly_income) changes.monthly_income = Number(form.income);
    if (form.currency !== family.base_currency) changes.base_currency = form.currency;
    if (form.rate !== "" && Number(form.rate) !== family.usd_rate) changes.usd_rate = Number(form.rate);
    setSaved(false);
    setFailure("");
    if (!Object.keys(changes).length) return;
    if ((changes.monthly_income !== undefined && !(changes.monthly_income >= 0)) ||
        (changes.usd_rate !== undefined && !(changes.usd_rate > 0))) {
      setFailure("الدخل لازم يكون صفر أو أكثر، وسعر الدولار أكبر من صفر.");
      return;
    }
    setBusy(true);
    try {
      await updateFamily(changes);
      setSaved(true);
      reload();
    } catch (error) {
      setFailure(message(error));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <h2 className="mb-2 font-semibold">إعدادات العائلة</h2>
      <form onSubmit={submit} noValidate>
        <FormError message={failure} />
        {saved && <p role="status" className="mb-3 text-sm font-semibold text-green-700">تم الحفظ ✅</p>}
        <div className="grid gap-x-3 sm:grid-cols-2">
          <Field label="اسم العائلة" value={form.name} maxLength={100} onChange={(e) => setForm({ ...form, name: e.target.value })} />
          <Field label="الدخل الشهري" type="number" inputMode="decimal" min={0} dir="ltr" value={form.income}
            onChange={(e) => setForm({ ...form, income: e.target.value })} />
          <Field label="عملة الأساس">
            {(id) => (
              <select id={id} className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2" value={form.currency}
                onChange={(e) => setForm({ ...form, currency: e.target.value as Currency })}>
                {Object.entries(CURRENCY_NAMES).map(([code, name]) => <option key={code} value={code}>{name}</option>)}
              </select>
            )}
          </Field>
          <Field label="سعر الدولار (ليرة جديدة لكل دولار)" type="number" inputMode="decimal" min={0} dir="ltr"
            value={form.rate} placeholder="غير محدد" onChange={(e) => setForm({ ...form, rate: e.target.value })} />
        </div>
        <div className="sm:w-48"><SubmitButton busy={busy} label="حفظ" /></div>
      </form>
    </Card>
  );
}

/** The family page of a manager (members, invites, settings); a member gets a short note and no request. */
export default function FamilyPage() {
  const { profile } = useProfile();
  if (!profile) return <Page title="العائلة"><Loading /></Page>;
  if (profile.member.role !== "manager") {
    return <Page title="العائلة"><LoadError message="هذه الصفحة لمسؤول العائلة فقط." /></Page>;
  }
  return (
    <Page title="العائلة">
      <div className="space-y-4">
        <Members me={profile.member.id} />
        <Invites />
        <Settings />
      </div>
    </Page>
  );
}
