/**
 * The confirmation card of an edit or a deletion (docs/ARCHITECTURE.md §6.5, §10). The buttons call
 * POST /actions/{id}/confirm or /cancel; afterwards the card is disabled and shows the outcome, and `onAnswered` hands
 * the server's answer to the chat, which shows it as two messages (the server wrote them into the conversation).
 * A 409 means the action is no longer pending: it expired after 10 minutes, or the member already answered «اي» or
 * «لا» in the chat, which stays possible. A card of an earlier message carries its action's `status`: when that is no
 * longer `pending`, the card opens disabled, with its outcome.
 */
import { useState, type ReactNode } from "react";

import {
  ApiError, cancelAction, confirmAction, MESSAGES, type ActionResult, type ActionStatus, type PendingAction,
} from "../api/client";
import DateText from "./DateText";
import { currencyName, formatAmount } from "./format";

const FIELD_NAMES: Record<string, string> = {
  amount: "المبلغ",
  category: "الفئة",
  currency: "العملة",
  date: "التاريخ",
  description: "الوصف",
};

const EXPIRED = "انتهت مهلة التأكيد.";
const CANCELLED = "أُلغي الطلب، وما تغيّر شي.";

/** The server's 409 text names the action's state ("action #5 is already expired"). */
function conflictMessage(serverMessage: string): string {
  if (serverMessage.includes("confirmed")) return "هذا الطلب نُفّذ من قبل.";
  if (serverMessage.includes("cancelled")) return "هذا الطلب أُلغي من قبل.";
  return EXPIRED;
}

/** One requested change as text: amounts formatted, a currency by its Arabic name, a date isolated left to right. */
function changeValue(field: string, value: unknown): ReactNode {
  if (field === "amount" && typeof value === "number") return formatAmount(value);
  if (field === "currency" && typeof value === "string") return currencyName(value);
  if (field === "date" && typeof value === "string") return <DateText value={value} />;
  return String(value);
}

type State = { phase: "open" | "busy" } | { phase: "done"; text: string; ok: boolean };

/**
 * The card's state from the action's status: done with its outcome when confirmed, cancelled or expired, open
 * otherwise.
 */
function initialState(status: ActionStatus | undefined, deleting: boolean): State {
  if (status === "confirmed") return { phase: "done", ok: true, text: deleting ? "تم الحذف ✅" : "تم التعديل ✅" };
  if (status === "cancelled") return { phase: "done", ok: false, text: CANCELLED };
  if (status === "expired") return { phase: "done", ok: false, text: EXPIRED };
  return { phase: "open" };
}

interface Props {
  pending: PendingAction;
  onAnswered?: (result: ActionResult) => void;
}

/**
 * The card of a pending edit or deletion (`pending` from POST /chat): the expense, the requested changes for an edit,
 * and the two buttons. After an answer it shows the outcome and calls `onAnswered` with the server's result; a 409
 * becomes the matching outcome, any other failure brings the buttons back with a message.
 */
export default function ConfirmationCard({ pending, onAnswered }: Props) {
  const deleting = pending.action === "delete_expense";
  const [state, setState] = useState<State>(() => initialState(pending.status, deleting));
  const [failure, setFailure] = useState("");
  const { expense } = pending;

  async function answer(confirm: boolean) {
    setState({ phase: "busy" });
    setFailure("");
    try {
      const result = confirm ? await confirmAction(pending.confirmation_id) : await cancelAction(pending.confirmation_id);
      setState(initialState(result.status, deleting));
      onAnswered?.(result);
    } catch (error) {
      if (error instanceof ApiError && error.status === 409) {
        setState({ phase: "done", ok: false, text: conflictMessage(error.serverMessage) });
      } else {
        // A network error or similar: the action may still be pending, so the buttons come back.
        setFailure(error instanceof ApiError ? error.message : MESSAGES.unexpected);
        setState({ phase: "open" });
      }
    }
  }

  const disabled = state.phase !== "open";
  return (
    <section
      aria-label={deleting ? "تأكيد الحذف" : "تأكيد التعديل"}
      className={`mt-3 rounded-xl p-3 text-sm ring-1 ${disabled ? "bg-slate-50 ring-slate-200" : "bg-white ring-teal-300"}`}
    >
      <p className="font-semibold">{deleting ? "تأكيد حذف المصروف" : "تأكيد تعديل المصروف"}</p>
      <p className="mt-1 text-slate-700">
        {formatAmount(expense.amount)} {currencyName(expense.currency)} · {expense.category} ·{" "}
        <DateText value={expense.expense_date} />
        {expense.description && ` · ${expense.description}`}
      </p>
      {!deleting && pending.changes && (
        <ul className="mt-1 list-disc ps-5 text-slate-700">
          {Object.entries(pending.changes).map(([field, value]) => (
            <li key={field}>
              {FIELD_NAMES[field] ?? field} ← {changeValue(field, value)}
            </li>
          ))}
        </ul>
      )}
      {state.phase === "done" ? (
        <p role="status" className={`mt-2 font-semibold ${state.ok ? "text-green-700" : "text-slate-600"}`}>
          {state.text}
        </p>
      ) : (
        <>
          <p className="mt-2 text-xs text-slate-500">ينتهي هذا الطلب خلال 10 دقائق. يمكنك أيضاً الرد بـ «اي» أو «لا».</p>
          {failure && <p role="alert" className="mt-2 text-red-700">{failure}</p>}
          <div className="mt-2 flex gap-2">
            <button type="button" disabled={disabled} onClick={() => answer(true)}
              className="rounded-lg bg-teal-700 px-4 py-1.5 font-semibold text-white hover:bg-teal-800 disabled:opacity-60">
              تأكيد
            </button>
            <button type="button" disabled={disabled} onClick={() => answer(false)}
              className="rounded-lg px-4 py-1.5 font-semibold text-slate-700 ring-1 ring-slate-300 hover:bg-slate-100 disabled:opacity-60">
              إلغاء
            </button>
          </div>
        </>
      )}
    </section>
  );
}
