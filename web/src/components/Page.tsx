/**
 * The frame of a page after login (docs/ARCHITECTURE.md §10): a title, an optional line under it, and the states every
 * page shares while it loads its own data (decision A of step 9a): loading, and the server's refusal.
 */
import type { ReactNode } from "react";

interface Props {
  title: string;
  note?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
}

/** The page frame: `title`, optional `actions` on the same line, an optional `note` under it, then the content. */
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

/** The shared "تحميل…" line shown while a page loads its data. */
export function Loading() {
  return <p className="py-8 text-center text-sm text-slate-500">تحميل…</p>;
}

/** The server's refusal or a network error when a page could not load, as an alert. */
export function LoadError({ message }: { message: string }) {
  return (
    <p role="alert" className="rounded-xl bg-red-50 px-4 py-3 text-sm text-red-700 ring-1 ring-red-200">
      {message}
    </p>
  );
}

/** A white card, the building block of the pages. */
export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <section className={`rounded-2xl bg-white p-4 shadow-sm ring-1 ring-slate-200 ${className}`}>{children}</section>;
}
