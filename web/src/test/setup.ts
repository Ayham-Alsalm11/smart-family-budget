/**
 * إعداد Vitest (docs/ARCHITECTURE.md §10): مطابِقات DOM، وتنظيف DOM وlocalStorage بعد كل اختبار، وResizeObserver الذي
 * تحتاجه Recharts ولا يوجد في jsdom.
 */
import "@testing-library/jest-dom/vitest";

import { cleanup } from "@testing-library/react";
import { afterEach, vi } from "vitest";

if (!("ResizeObserver" in globalThis)) {
  globalThis.ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
}

afterEach(() => {
  cleanup();
  localStorage.clear();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});
