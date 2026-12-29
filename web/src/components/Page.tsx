/**
 * إطار الصفحة بعد الدخول (docs/ARCHITECTURE.md §10): عنوان، وسطر اختياري تحته، والحالات المشتركة بين كل الصفحات أثناء
 * تحميل بياناتها (القرار A في الخطوة 9a): التحميل، ورفض الخادم.
 */
import type { ReactNode } from "react";

interface Props {
  title: string;
  note?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
}

/** إطار الصفحة: `title`، ثم `actions` اختيارية في السطر نفسه، ثم `note` اختيارية تحته، ثم المحتوى. */
export default function Page({ title, note, actions, children }: Props) {
  return (
    <main className="mx-auto max-w-5xl px-4 py-5">
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <h1 className="text-xl font-bold">{title}</h1>
        <div className="ms-auto flex flex-wrap items-center gap-2">{actions}</div>
      </div>
      {note && <p className="-mt-2 mb-4 text-sm text-slate-500">{note}</p>}
      {children}
    </main>
  );
}

/** سطر «تحميل…» المشترك، ويظهر أثناء تحميل الصفحة لبياناتها. */
export function Loading() {
  return <p className="py-8 text-center text-sm text-slate-500">تحميل…</p>;
}

/** رفض الخادم أو خطأ الشبكة عندما يتعذر تحميل الصفحة، على شكل تنبيه. */
export function LoadError({ message }: { message: string }) {
  return (
    <p role="alert" className="rounded-xl bg-red-50 px-4 py-3 text-sm text-red-700 ring-1 ring-red-200">
      {message}
    </p>
  );
}

/** بطاقة بيضاء، وهي وحدة بناء الصفحات. */
export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <section className={`rounded-2xl bg-white p-4 shadow-sm ring-1 ring-slate-200 ${className}`}>{children}</section>;
}
