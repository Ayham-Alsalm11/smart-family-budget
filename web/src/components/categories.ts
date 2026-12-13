/**
 * The 12 expense categories, in the server's order (backend/app/db/categories.py, §4), for the filters and forms of
 * the web pages (docs/ARCHITECTURE.md §10). The server checks every name it receives, so a copy here cannot let a
 * wrong category in.
 */
export const CATEGORIES = [
  "أكل وشرب",
  "بنزين ومواصلات",
  "فواتير",
  "إيجار",
  "صحة",
  "تعليم",
  "ملابس",
  "ترفيه",
  "ادخار",
  "هدايا ومناسبات",
  "صيانة",
  "متفرقات",
] as const;
