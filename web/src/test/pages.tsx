/**
 * عرض صفحة من الخطوة 9b في الاختبارات (docs/ARCHITECTURE.md §10): داخل مسار يعطيها outlet فيه الملف الشخصي كما يفعل
 * AppLayout، مع fetch وهمية تجيب حسب الطريقة (method) والمسار.
 */
import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter, Outlet, Route, Routes } from "react-router";
import { vi } from "vitest";

import type { Profile, Role } from "../api/client";
import { saveToken } from "../auth/session";
import { json, stubFetch } from "./http";

export function profileOf(role: Role): Profile {
  return {
    member: { id: role === "manager" ? 1 : 2, name: role === "manager" ? "أبو سامر" : "أم سامر", username: role, role,
              is_active: true, created_at: "2026-12-01T10:00:00" },
    family: { id: 1, name: "عائلة سامر", monthly_income: 5000000, base_currency: "SYP_OLD", usd_rate: 120 },
  };
}

type Answer = Response | ((body: unknown, url: string) => Response);

/** يربط `routes` كل "METHOD /path" (المسار بلا الاستعلام) بجواب، وأي شيء آخر 404. */
export function openPage(page: ReactElement, role: Role, routes: Record<string, Answer>) {
  saveToken("t");
  const reload = vi.fn();
  const fake = stubFetch((url, init) => {
    const path = new URL(url).pathname;
    const answer = routes[`${init.method ?? "GET"} ${path}`];
    if (!answer) return json(404, { error: { code: "not_found", message: `no fake for ${path}` } });
    return typeof answer === "function" ? answer(init.body ? JSON.parse(String(init.body)) : undefined, url) : answer.clone();
  });
  render(
    <MemoryRouter>
      <Routes>
        <Route element={<Outlet context={{ profile: profileOf(role), reload }} />}>
          <Route path="/" element={page} />
        </Route>
      </Routes>
    </MemoryRouter>,
  );
  return { fake, reload };
}
