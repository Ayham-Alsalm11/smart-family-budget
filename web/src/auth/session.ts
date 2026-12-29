/**
 * رمز الدخول (JWT) في localStorage (docs/ARCHITECTURE.md §10، القرار C).
 *
 * هذا مقبول هنا لسببين: يحيّد React كل نص يعرضه ويُعرض Markdown الوكيل بلا HTML خام، فلا يمكن حقن سكربت يقرأ الرمز؛
 * ويفحص الخادم كل صلاحية بنفسه، فلا يقول الرمز إلا من هو العضو (§5). وقد يكون التخزين ممنوعاً (النوافذ الخاصة)، لذلك
 * كل وصول إليه محمي.
 */
const TOKEN_KEY = "mizan.token";

/** رمز الدخول المحفوظ، أو null إذا لم يوجد أو كان التخزين ممنوعاً. */
export function getToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

/** تحفظ الرمز بعد الدخول أو التسجيل، ولا تفعل شيئاً وبصمت إذا كان التخزين ممنوعاً. */
export function saveToken(token: string): void {
  try {
    localStorage.setItem(TOKEN_KEY, token);
  } catch {
    // بلا تخزين يحتاج العضو إلى الدخول من جديد في الزيارة التالية، ولا يتعطل شيء آخر.
  }
}

/** تنسى الرمز (تسجيل خروج، أو 401 من الخادم). */
export function clearToken(): void {
  try {
    localStorage.removeItem(TOKEN_KEY);
  } catch {
    // لم يُحفظ شيء أصلاً.
  }
}
