/**
 * Display helpers shared by every page (docs/ARCHITECTURE.md §10, step 9b decisions G and H): currency names, amounts
 * and dates, each written one way only, as the server writes them in its replies.
 */
import type { Currency } from "../api/client";

/** The names the server uses in its own replies (§6.4), so the page and the chat never disagree. */
export const CURRENCY_NAMES: Record<Currency, string> = {
  SYP_OLD: "ليرة قديمة",
  SYP_NEW: "ليرة جديدة",
  USD: "دولار",
};

/** The Arabic name of a currency code; an unknown code is shown as it is. */
export function currencyName(code: string): string {
  return CURRENCY_NAMES[code as Currency] ?? code;
}

/** Western digits with thousands separators, as the agent writes them ("5,000"). */
export function formatAmount(value: number): string {
  return new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 }).format(value);
}

/** An amount with its currency name: "5,000 ليرة قديمة". */
export function formatMoney(value: number, currency: string): string {
  return `${formatAmount(value)} ${currencyName(currency)}`;
}

/** YYYY-MM-DD from an ISO date or timestamp. */
export function formatDate(value: string): string {
  return value.slice(0, 10);
}

// Unicode isolates (LRI … PDI): the same as <bdi dir="ltr">, but usable inside plain text and Markdown.
const LRI = "⁦";
const PDI = "⁩";
const DATE = /(?<![\d⁦])(\d{4}-\d{2}(?:-\d{2})?)(?![\d⁩])/g;

/**
 * Dates (YYYY-MM-DD or YYYY-MM) inside right-to-left text kept left to right: without this, the browser's bidi rules
 * show "2026-11-17" as "17-11-2026" in an Arabic sentence (seen in the student's trial).
 */
export function isolateDates(text: string): string {
  return text.replace(DATE, `${LRI}$1${PDI}`);
}
