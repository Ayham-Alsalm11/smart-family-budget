/**
 * نافذة حوار داخل الصفحة (docs/ARCHITECTURE.md §10، القراران C وF في الخطوة 9b)، للتعديل ولتأكيد الحذف أو الإزالة،
 * بدل window.confirm التي لا يمكن تنسيقها ولا عرضها من اليمين إلى اليسار ولا اختبارها. يغلقها Escape، ويأخذ أول حقل
 * أو زر التركيز (focus).
 */
import { useEffect, useId, useRef, type ReactNode } from "react";

interface Props {
  title: string;
  onClose: () => void;
  children: ReactNode;
  /** القيمة alertdialog لسؤال يحتاج إلى جواب (حذف)، وdialog لنموذج. */
  role?: "dialog" | "alertdialog";
}

/**
 * نافذة فوق الصفحة بعنوان `title` حول `children`. يستدعي Escape الدالة `onClose`، وعند الفتح يأخذ أول حقل أو قائمة أو
 * زر داخلها التركيز. وتكون `role` alertdialog لسؤال يحتاج إلى جواب.
 */
export default function Dialog({ title, onClose, children, role = "dialog" }: Props) {
  const titleId = useId();
  const box = useRef<HTMLDivElement>(null);
  // أحدث onClose، ويقرؤها المستمع: دالة جديدة في كل عرض يجب ألا تعيد التركيز إلى الأعلى.
  const close = useRef(onClose);
  close.current = onClose;

  useEffect(() => {
    box.current?.querySelector<HTMLElement>("input, select, button")?.focus();
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") close.current();
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  return (
    <div className="fixed inset-0 z-20 flex items-end justify-center bg-slate-900/40 p-4 sm:items-center">
      <div ref={box} role={role} aria-modal="true" aria-labelledby={titleId}
        className="w-full max-w-md rounded-2xl bg-white p-5 shadow-xl">
        <h2 id={titleId} className="mb-3 text-lg font-bold">{title}</h2>
        {children}
      </div>
    </div>
  );
}

/**
 * زرا التأكيد والإلغاء في نافذة حوار. تجعل `submit` الأول يرسل نموذجه بدل استدعاء `onConfirm`، وتلوّنه `danger`
 * بالأحمر، وتعطّله `busy` ويظهر «لحظة…».
 */
export function DialogButtons({
  confirm, onCancel, busy = false, danger = false, submit = false, onConfirm, cancel = "إلغاء",
}: {
  confirm: string; onCancel: () => void; busy?: boolean; danger?: boolean; submit?: boolean; onConfirm?: () => void;
  cancel?: string;
}) {
  return (
    <div className="mt-4 flex gap-2">
      <button type={submit ? "submit" : "button"} disabled={busy} onClick={submit ? undefined : onConfirm}
        className={`rounded-lg px-4 py-2 font-semibold text-white disabled:opacity-60 ${
          danger ? "bg-red-700 hover:bg-red-800" : "bg-teal-700 hover:bg-teal-800"}`}>
        {busy ? "لحظة…" : confirm}
      </button>
      <button type="button" onClick={onCancel} className="rounded-lg px-4 py-2 font-semibold text-slate-700 ring-1 ring-slate-300 hover:bg-slate-100">
        {cancel}
      </button>
    </div>
  );
}
