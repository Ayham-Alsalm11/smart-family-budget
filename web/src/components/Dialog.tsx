/**
 * A dialog inside the page (docs/ARCHITECTURE.md §10, step 9b decisions C and F), used for edits and for confirming
 * a deletion or a removal instead of window.confirm, which cannot be styled, read right to left, or tested.
 * Escape closes it; the first field or button takes the focus.
 */
import { useEffect, useId, useRef, type ReactNode } from "react";

interface Props {
  title: string;
  onClose: () => void;
  children: ReactNode;
  /** alertdialog for a question that needs an answer (a deletion), dialog for a form. */
  role?: "dialog" | "alertdialog";
}

/**
 * A modal box titled `title` around `children`. Escape calls `onClose`; on opening, the first input, select or button
 * inside takes the focus. `role` is alertdialog for a question that needs an answer.
 */
export default function Dialog({ title, onClose, children, role = "dialog" }: Props) {
  const titleId = useId();
  const box = useRef<HTMLDivElement>(null);
  // The latest onClose, read by the listener: a new function each render must not move the focus back to the top.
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
 * The confirm and cancel buttons of a dialog. `submit` makes the first one submit its form instead of calling
 * `onConfirm`; `danger` colours it red; `busy` disables it and shows "لحظة…".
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
