/**
 * تاريخ يُعرض بصيغة YYYY-MM-DD ومعزول من اليسار إلى اليمين (docs/ARCHITECTURE.md §10، القرار G2 في الخطوة 9b)، حتى لا
 * يعيد السطر العربي حوله ترتيبه إلى "17-11-2026".
 */
import { formatDate } from "./format";

/** يعرض `value` (تاريخ ISO أو تاريخ مع وقت) بصيغة YYYY-MM-DD داخل عنصر <bdi> من اليسار إلى اليمين. */
export default function DateText({ value }: { value: string }) {
  return <bdi dir="ltr">{formatDate(value)}</bdi>;
}
