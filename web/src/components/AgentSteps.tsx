/**
 * لوحة خطوات الوكيل تحت الرد (docs/ARCHITECTURE.md §8 `steps[]`، و§10)، مطوية افتراضياً: كل استدعاء أداة مع حالته
 * الملونة وزمنه ووسائطه.
 *
 * لماذا؟ لتُري المستخدم واللجنة ما فعله الوكيل ليصل إلى الجواب: كل سطر فيها استدعاء أداة نفّذته حلقة ReAct
 * (backend/app/agent/loop.py)، كما سجّله الخادم لا كما يصفه النموذج.
 *
 * تبقى الوسائط من اليسار إلى اليمين بصيغة JSON لكن بالخط العربي: الخط أحادي العرض (monospace) لا يصل الحروف العربية،
 * فكانت «بنزين» تظهر حروفاً منفصلة (الخطوة 9b، القرار G1).
 */
import { useId, useState } from "react";

import type { Step } from "../api/client";

// الأخضر نجاح، والأصفر توقف ينتظر تأكيد المستخدم، والأحمر رفض من الخادم (صلاحية أو وسائط خاطئة).
const STATUS_COLOURS: Record<string, string> = {
  ok: "bg-green-100 text-green-800",
  confirmation_required: "bg-yellow-100 text-yellow-800",
  forbidden: "bg-red-100 text-red-800",
  invalid_args: "bg-red-100 text-red-800",
};
const OTHER_STATUS = "bg-slate-100 text-slate-700";

/**
 * لوحة مطوية لاستدعاءات الأدوات في رد (`steps` من POST /chat): زر فيه عددها، وعند الفتح اسم كل أداة، ولون حالتها
 * (STATUS_COLOURS)، وزمنها بالميلي ثانية، ووسائطها بصيغة JSON.
 */
export default function AgentSteps({ steps }: { steps: Step[] }) {
  const [open, setOpen] = useState(false);
  const panelId = useId();
  return (
    <div className="mt-2 text-sm">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen(!open)}
        className="text-xs font-semibold text-slate-500 hover:text-teal-700"
      >
        {open ? "▾" : "◂"} خطوات الوكيل ({steps.length})
      </button>
      {open && (
        <div id={panelId} className="mt-2 space-y-2">
          {steps.length === 0 && <p className="text-xs text-slate-500">لم يستدعِ الوكيل أي أداة.</p>}
          {steps.map((step, index) => (
            <div key={index} className="rounded-xl bg-slate-50 p-2 ring-1 ring-slate-200">
              <div className="flex flex-wrap items-center gap-2">
                <code dir="ltr" className="font-semibold">{step.tool}</code>
                <span className={`rounded-full px-2 py-0.5 text-xs ${STATUS_COLOURS[step.status] ?? OTHER_STATUS}`}>
                  {step.status}
                </span>
                <span className="text-xs text-slate-500" dir="ltr">{step.latency_ms} ms</span>
              </div>
              <pre dir="ltr" data-font="arabic" className="mt-1 overflow-x-auto whitespace-pre-wrap break-words text-left font-sans text-xs text-slate-600">
                {JSON.stringify(step.arguments)}
              </pre>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
