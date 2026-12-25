/**
 * A date shown as YYYY-MM-DD and isolated left to right (docs/ARCHITECTURE.md §10, step 9b decision G2), so that an
 * Arabic line around it never reorders it to "17-11-2026".
 */
import { formatDate } from "./format";

/** Renders `value` (an ISO date or date-time) as YYYY-MM-DD inside a left-to-right <bdi>. */
export default function DateText({ value }: { value: string }) {
  return <bdi dir="ltr">{formatDate(value)}</bdi>;
}
