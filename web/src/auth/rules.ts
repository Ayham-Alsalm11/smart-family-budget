/**
 * قواعد الحساب في §5، وتُفحص قبل الإرسال حتى يرى العضو رسالة واضحة فوراً (docs/ARCHITECTURE.md §5 و§10). يعيد الخادم
 * فحصها ويبقى صاحب القرار.
 */
const USERNAME = /^[a-zA-Z0-9_.]{3,30}$/;
const MAX_PASSWORD_BYTES = 72; // حد bcrypt، والحرف العربي يأخذ بايتين
const INVITE_CODE = /^[A-Z0-9]{8}$/;

/** الرسالة العربية لاسم مستخدم غير صالح (فارغ، أو ليس من 3 إلى 30 محرفاً من a-z و0-9 و_ و.)، أو null إذا كان صالحاً. */
export function checkUsername(value: string): string | null {
  if (!value.trim()) return "اكتب اسم المستخدم.";
  if (!USERNAME.test(value.trim())) return "اسم المستخدم من 3 إلى 30 حرفاً: أحرف إنكليزية وأرقام و_ و. فقط.";
  return null;
}

/** رسالة كلمة سر أقصر من 8 أحرف أو أطول من 72 بايتاً (حد bcrypt)، أو null. */
export function checkNewPassword(value: string): string | null {
  if (value.length < 8) return "كلمة المرور 8 أحرف على الأقل.";
  if (new TextEncoder().encode(value).length > MAX_PASSWORD_BYTES) return "كلمة المرور أطول من المسموح.";
  return null;
}

/** رسالة الحقل `label` إذا كان فارغاً أو أطول من `limit` محرفاً بعد حذف الفراغات من طرفيه، أو null. */
export function checkName(value: string, label: string, limit: number): string | null {
  const length = value.trim().length;
  if (length === 0) return `اكتب ${label}.`;
  if (length > limit) return `${label} من 1 إلى ${limit} حرفاً.`;
  return null;
}

/** رسالة دخل شهري فارغ أو ليس رقماً أو سالب، أو null. */
export function checkIncome(value: string): string | null {
  if (value.trim() === "") return "اكتب الدخل الشهري.";
  const income = Number(value);
  if (!Number.isFinite(income) || income < 0) return "الدخل الشهري رقم صفر أو أكثر.";
  return null;
}

/** رمز الدعوة كما يتوقعه الخادم: بلا فراغات في طرفيه وبأحرف كبيرة. */
export function normaliseInviteCode(value: string): string {
  return value.trim().toUpperCase();
}

/** رسالة رمز دعوة ليس من 8 أحرف أو أرقام بعد التطبيع، أو null. */
export function checkInviteCode(value: string): string | null {
  return INVITE_CODE.test(normaliseInviteCode(value)) ? null : "كود الدعوة 8 أحرف وأرقام.";
}

/** الأخطاء التي ليست null حسب الحقل. الكائن الفارغ يعني أن النموذج جاهز للإرسال. */
export function collectErrors(checks: Record<string, string | null>): Record<string, string> {
  return Object.fromEntries(Object.entries(checks).filter((entry): entry is [string, string] => entry[1] !== null));
}
