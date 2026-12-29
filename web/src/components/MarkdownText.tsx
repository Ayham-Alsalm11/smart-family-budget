/**
 * رد الوكيل على شكل Markdown بسيط (docs/ARCHITECTURE.md §10، القرار D): الخط العريض والقوائم والأسطر فقط. يُحذف HTML
 * الخام (`skipHtml`)، ويُختصر أي عنصر آخر، ومنه الروابط، إلى نصه: رد النموذج نص غير موثوق. وتُعزل التواريخ في النص من
 * اليسار إلى اليمين (الخطوة 9b، القرار G2).
 */
import Markdown from "react-markdown";

import { isolateDates } from "./format";

const ALLOWED = ["p", "strong", "em", "ul", "ol", "li", "br"];

/** السطر الجديد الواحد في نص الوكيل نهاية سطر (تستعمله معاينات الخادم)، وليس فراغاً. */
function withLineBreaks(text: string): string {
  return text.replace(/\r\n/g, "\n").replace(/([^\n])\n(?!\n)/g, "$1  \n");
}

/** يعرض `text` Markdown مقيَّداً (عناصر ALLOWED فقط، وبلا HTML خام)، والتواريخ معزولة. */
export default function MarkdownText({ text }: { text: string }) {
  return (
    <div className="space-y-2 leading-relaxed [&_ol]:list-decimal [&_ol]:ps-5 [&_ul]:list-disc [&_ul]:ps-5">
      <Markdown skipHtml allowedElements={ALLOWED} unwrapDisallowed>
        {withLineBreaks(isolateDates(text))}
      </Markdown>
    </div>
  );
}
