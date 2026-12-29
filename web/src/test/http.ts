/** دالة fetch وهمية للاختبارات (docs/ARCHITECTURE.md §10): بلا خادم وبلا Groq أبداً. */
import { vi } from "vitest";

export function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

export function apiError(status: number, code: string, message: string, fields?: string[]): Response {
  return json(status, { error: { code, message, ...(fields ? { fields } : {}) } });
}

type Handler = (url: string, init: RequestInit) => Response | Promise<Response>;

/** تستبدل fetch: يذهب كل استدعاء إلى `handler` مع العنوان والخيارات، ويسجّل البديل الاستدعاءات. */
export function stubFetch(handler: Handler) {
  const fake = vi.fn((input: RequestInfo | URL, init: RequestInit = {}) => Promise.resolve(handler(String(input), init)));
  vi.stubGlobal("fetch", fake);
  return fake;
}

/** ما أرسله استدعاء fetch رقم n: العنوان والخيارات وجسم JSON. */
export function sent(fake: ReturnType<typeof stubFetch>, index: number) {
  const [url, init = {}] = fake.mock.calls[index] ?? [];
  return { url: String(url), init: init as RequestInit, body: init?.body ? JSON.parse(String(init.body)) : undefined };
}

/** استجابة يطلقها الاختبار متى أراد، ليرى الصفحة وهي تنتظر. */
export function deferred() {
  let release!: (response: Response) => void;
  const promise = new Promise<Response>((resolve) => {
    release = resolve;
  });
  return { promise, release };
}
