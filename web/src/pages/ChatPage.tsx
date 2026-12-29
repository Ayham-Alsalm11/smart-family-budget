/**
 * المحادثة مع الوكيل (docs/ARCHITECTURE.md §6.5 و§8 و§10)، قلب الخطوة 9a.
 *
 * رحلة الرسالة من جهة الواجهة: يكتب العضو رسالة، فترسلها `sendMessage` إلى POST /chat، ويشغّل الخادم دور الوكيل
 * كاملاً (backend/app/agent/loop.py)، ثم يعود رد واحد فيه النص والتنبيهات وخطوات الوكيل، وبطاقة تأكيد إن كان هناك
 * تعديل أو حذف. لا يوجد منطق وكيل في الواجهة، فهي تعرض ما قرره الخادم فقط.
 *
 * تأتي الرسائل السابقة من GET /messages مع ما أعاده /chat لكل رد: خطواته وتنبيهاته وبطاقة تأكيده، وتُعرض بالمكونات
 * نفسها. والبطاقة التي لم تعد عمليتها معلّقة تُفتح معطَّلة ومعها نتيجتها.
 *
 * يكتب الخادم جواب الزر في المحادثة (الخطوة 8b)، فتضيف الصفحة الرسالتين نفسيهما من استجابة الزر: ما على الشاشة هو ما
 * ستعرضه إعادة التحميل.
 */
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";

import {
  ApiError, getMessages, MESSAGES, sendMessage, type ActionResult, type BudgetAlert, type PendingAction, type Step,
  type StoredMessage,
} from "../api/client";
import AgentSteps from "../components/AgentSteps";
import AlertBar from "../components/AlertBar";
import ConfirmationCard from "../components/ConfirmationCard";
import MarkdownText from "../components/MarkdownText";

export const MAX_MESSAGE = 1000; // كما في الخادم (§8)
const EXAMPLES = ["دفعت 5000 بنزين", "كم صرفنا هالشهر؟", "كيف بوفّر هالشهر؟"];

/** فقاعة واحدة في المحادثة: رسالة العضو، أو رد الوكيل مع خطواته وتنبيهاته وبطاقته، أو خطأ محلي. */
type Item =
  | { kind: "user"; key: string; text: string }
  | { kind: "assistant"; key: string; text: string; steps?: Step[]; alerts?: BudgetAlert[]; pending?: PendingAction }
  | { kind: "error"; key: string; text: string };

let nextKey = 0;
const key = () => `local-${nextKey++}`;

/** العناوين التي يكتبها الخادم لجواب الزر، كما على زري البطاقة. */
const BUTTON_LABELS = { confirmed: "تأكيد", cancelled: "إلغاء" } as const;

/** رسالة محفوظة من GET /messages على شكل فقاعة، مع الخطوات والتنبيهات والبطاقة المحفوظة مع الرد. */
function fromHistory(m: StoredMessage): Item {
  if (m.role === "user") return { kind: "user", key: `m-${m.id}`, text: m.content };
  return { kind: "assistant", key: `m-${m.id}`, text: m.content, steps: m.steps, alerts: m.alerts, pending: m.pending_action };
}

/**
 * الرسالتان اللتان كتبهما الخادم لجواب زر. الخطوة هي سطر الخادم نفسه confirm_action أو cancel_action. وليس في استجابة
 * الزر توقيت، فيظهر زمنها 0 إلى أن يُعاد تحميل الصفحة.
 */
function fromButton(result: ActionResult): Item[] {
  const confirmed = result.status === "confirmed";
  const step: Step = {
    step: 0,
    tool: confirmed ? "confirm_action" : "cancel_action",
    arguments: { action_id: result.id, tool: result.action },
    status: "ok",
    latency_ms: 0,
  };
  return [
    { kind: "user", key: `m-${result.message_id}`, text: BUTTON_LABELS[result.status] },
    { kind: "assistant", key: key(), text: result.reply, steps: [step], alerts: [] },
  ];
}

/**
 * المحادثة: تحمّل الرسائل، وترسل رسالة بـ Enter (وShift+Enter لسطر جديد) ما دام لا رد منتظراً، وتعرض كل رد مع
 * تنبيهاته ولوحة خطواته وبطاقة تأكيده. ويصير الطلب الفاشل فقاعة خطأ، ويضيف جواب البطاقة الرسالتين اللتين كتبهما
 * الخادم له.
 */
export default function ChatPage() {
  const [items, setItems] = useState<Item[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [draft, setDraft] = useState("");
  const [waiting, setWaiting] = useState(false);
  const input = useRef<HTMLTextAreaElement>(null);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let active = true;
    getMessages()
      .then((messages) => {
        if (!active) return;
        setItems(messages.map(fromHistory));
      })
      .catch((error) => active && setLoadError(error instanceof ApiError ? error.message : MESSAGES.unexpected))
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    end.current?.scrollIntoView?.({ block: "end" });
  }, [items, waiting]);

  // الصندوق معطَّل أثناء انتظار الرد، فلا يستطيع استعادة التركيز إلا بعد تفعيله من جديد.
  useEffect(() => {
    if (!waiting) input.current?.focus();
  }, [waiting]);

  async function send(event?: FormEvent) {
    event?.preventDefault();
    const text = draft.trim();
    if (!text || waiting) return;
    // تظهر رسالة العضو فوراً قبل وصول الرد، ثم يُنتظر الدور كله: قد يحوي عدة خطوات للنموذج.
    setItems((current) => [...current, { kind: "user", key: key(), text }]);
    setDraft("");
    setWaiting(true);
    try {
      const reply = await sendMessage(text);
      setItems((current) => [...current, { kind: "assistant", key: key(), text: reply.reply, steps: reply.steps,
        alerts: reply.alerts, pending: reply.pending_action }]);
    } catch (error) {
      const message = error instanceof ApiError ? error.message : MESSAGES.unexpected;
      setItems((current) => [...current, { kind: "error", key: key(), text: message }]);
    } finally {
      setWaiting(false);
    }
  }

  function onAnswered(result: ActionResult) {
    setItems((current) => [...current, ...fromButton(result)]);
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    // يرسل Enter، ويبدأ Shift+Enter سطراً جديداً، أما Enter الذي يؤكد اختياراً في أداة الإدخال (IME) فلا يفعل أياً
    // منهما.
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      void send();
    }
  }

  const empty = !loading && !loadError && items.length === 0;
  return (
    <div className="mx-auto flex h-full max-w-3xl flex-col">
      <div className="flex-1 space-y-3 overflow-y-auto px-4 py-4" aria-live="polite">
        {loading && <p className="text-center text-sm text-slate-500">تحميل المحادثة…</p>}
        {loadError && <p role="alert" className="text-center text-sm text-red-700">{loadError}</p>}
        {empty && (
          <div className="mt-10 text-center">
            <p className="text-lg font-semibold">أهلاً! أنا ميزان، مساعد ميزانية العائلة.</p>
            <p className="mt-1 text-sm text-slate-500">اكتب مصروفاً أو اسأل عن مصاريفكم. مثلاً:</p>
            <div className="mt-4 flex flex-wrap justify-center gap-2">
              {EXAMPLES.map((example) => (
                <button key={example} type="button" onClick={() => { setDraft(example); input.current?.focus(); }}
                  className="rounded-full bg-white px-4 py-1.5 text-sm text-teal-800 ring-1 ring-teal-200 hover:bg-teal-50">
                  {example}
                </button>
              ))}
            </div>
          </div>
        )}
        {items.map((item) => {
          if (item.kind === "user") {
            return (
              <div key={item.key} className="flex justify-start">
                <p data-role="user" className="max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-ss-sm bg-teal-700 px-4 py-2 text-white">
                  {item.text}
                </p>
              </div>
            );
          }
          if (item.kind === "error") {
            return (
              <p key={item.key} role="alert" className="mx-auto max-w-[85%] rounded-xl bg-red-50 px-4 py-2 text-center text-sm text-red-700">
                {item.text}
              </p>
            );
          }
          return (
            <div key={item.key} className="flex justify-end">
              <div data-role="assistant" className="max-w-[85%] rounded-2xl rounded-se-sm bg-white px-4 py-2 shadow-sm ring-1 ring-slate-200">
                {item.alerts?.map((alert) => <AlertBar key={alert.category} alert={alert} />)}
                <MarkdownText text={item.text} />
                {item.pending && <ConfirmationCard pending={item.pending} onAnswered={onAnswered} />}
                {item.steps && <AgentSteps steps={item.steps} />}
              </div>
            </div>
          );
        })}
        {waiting && (
          <div className="flex justify-end">
            <p role="status" className="rounded-2xl bg-white px-4 py-2 text-sm text-slate-500 ring-1 ring-slate-200">
              ميزان يكتب…
            </p>
          </div>
        )}
        <div ref={end} />
      </div>
      <form onSubmit={send} className="border-t border-slate-200 bg-white px-4 py-3">
        <div className="flex items-end gap-2">
          <textarea
            ref={input}
            value={draft}
            maxLength={MAX_MESSAGE}
            rows={2}
            disabled={waiting}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={onKeyDown}
            aria-label="رسالتك"
            placeholder="اكتب رسالتك… (Shift+Enter لسطر جديد)"
            className="min-h-11 flex-1 resize-none rounded-xl border border-slate-300 px-3 py-2 outline-none focus:border-teal-600 focus:ring-2 focus:ring-teal-100 disabled:bg-slate-50"
          />
          <button type="submit" disabled={waiting || !draft.trim()}
            className="rounded-xl bg-teal-700 px-5 py-2.5 font-semibold text-white hover:bg-teal-800 disabled:cursor-not-allowed disabled:opacity-50">
            إرسال
          </button>
        </div>
        <p className="mt-1 text-xs text-slate-500" dir="ltr">{draft.length}/{MAX_MESSAGE}</p>
      </form>
    </div>
  );
}
