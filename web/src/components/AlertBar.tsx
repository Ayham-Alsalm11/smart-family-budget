/**
 * تنبيهات الميزانية التي عادت مع الرد، أشرطة ملونة فوقه (docs/ARCHITECTURE.md §7.1 و§10): كهرماني من 80 % من حد
 * الفئة، وأحمر من 100 %.
 */
import type { BudgetAlert } from "../api/client";
import { formatAmount } from "./format";

/**
 * تنبيه ميزانية واحد على شكل شريط: «تجاوزتم ميزانية» بالأحمر إذا كانت `status` هي over، وإلا «اقتربتم من حد ميزانية»
 * بالكهرماني، مع المبلغ المصروف والحد ونسبة الاستهلاك إذا أرسلها الخادم.
 */
export default function AlertBar({ alert }: { alert: BudgetAlert }) {
  const over = alert.status === "over";
  const used = alert.percent_used === null ? "" : ` (${Math.round(alert.percent_used)}%)`;
  return (
    <div
      role="status"
      data-status={alert.status}
      className={`mb-2 rounded-xl px-3 py-2 text-sm font-semibold ${
        over ? "bg-red-50 text-red-800 ring-1 ring-red-200" : "bg-amber-50 text-amber-900 ring-1 ring-amber-200"
      }`}
    >
      {over ? "تجاوزتم ميزانية" : "اقتربتم من حد ميزانية"} {alert.category}: {formatAmount(alert.spent)} من{" "}
      {formatAmount(alert.limit)}
      {used}
    </div>
  );
}
