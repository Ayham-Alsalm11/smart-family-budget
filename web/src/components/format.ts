/**
 * دوال عرض تشترك فيها كل الصفحات (docs/ARCHITECTURE.md §10، القراران G وH في الخطوة 9b): أسماء العملات والمبالغ
 * والتواريخ، ولكل منها طريقة كتابة واحدة، كما يكتبها الخادم في ردوده.
 */
import type { Currency } from "../api/client";

/** الأسماء التي يستعملها الخادم في ردوده (§6.4)، فلا تختلف الصفحة عن المحادثة أبداً. */
export const CURRENCY_NAMES: Record<Currency, string> = {
  SYP_OLD: "ليرة قديمة",
  SYP_NEW: "ليرة جديدة",
  USD: "دولار",
};

/** الاسم العربي لرمز عملة، والرمز غير المعروف يُعرض كما هو. */
export function currencyName(code: string): string {
  return CURRENCY_NAMES[code as Currency] ?? code;
}

/** أرقام غربية مع فواصل الآلاف، كما يكتبها الوكيل ("5,000"). */
export function formatAmount(value: number): string {
  return new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 }).format(value);
}

/** مبلغ مع اسم عملته: «5,000 ليرة قديمة». */
export function formatMoney(value: number, currency: string): string {
  return `${formatAmount(value)} ${currencyName(currency)}`;
}

/** الصيغة YYYY-MM-DD من تاريخ ISO أو من وقت كامل. */
export function formatDate(value: string): string {
  return value.slice(0, 10);
}

// محارف عزل الاتجاه في Unicode (LRI … PDI): مثل <bdi dir="ltr">، لكنها تصلح داخل النص العادي وMarkdown.
const LRI = "⁦";
const PDI = "⁩";
const DATE = /(?<![\d⁦])(\d{4}-\d{2}(?:-\d{2})?)(?![\d⁩])/g;

/**
 * تبقى التواريخ (YYYY-MM-DD أو YYYY-MM) داخل النص العربي من اليسار إلى اليمين: من دون ذلك تعرض قواعد الاتجاه في
 * المتصفح "2026-11-17" بالشكل "17-11-2026" في جملة عربية (ظهر ذلك في تجربة الطالب).
 */
export function isolateDates(text: string): string {
  return text.replace(DATE, `${LRI}$1${PDI}`);
}
