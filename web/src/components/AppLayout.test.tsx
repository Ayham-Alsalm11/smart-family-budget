/** The frame and its navigation (docs/ARCHITECTURE.md §5, §10, step 9b decision A): every page, the family page only for a manager. */
import { render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { describe, expect, it } from "vitest";

import { saveToken } from "../auth/session";
import { json, stubFetch } from "../test/http";
import AppLayout, { useProfile } from "./AppLayout";

function profile(role: "manager" | "member") {
  return { member: { id: 1, name: role === "manager" ? "أبو سامر" : "أم سامر", username: role, role, is_active: true,
                     created_at: "2026-12-01T10:00:00" },
           family: { id: 1, name: "عائلة سامر", monthly_income: 5000000, base_currency: "SYP_OLD", usd_rate: 120 } };
}

function ShowRole() {
  const { profile: found } = useProfile();
  return <p>الدور: {found?.member.role ?? "…"}</p>;
}

function open(role: "manager" | "member") {
  saveToken("t");
  stubFetch(() => json(200, profile(role)));
  render(
    <MemoryRouter initialEntries={["/chat"]}>
      <Routes>
        <Route element={<AppLayout />}>
          <Route path="/chat" element={<ShowRole />} />
        </Route>
      </Routes>
    </MemoryRouter>,
  );
}

describe("navigation by role", () => {
  it("a manager sees every page, the chat first, and the role reaches the page", async () => {
    open("manager");
    expect(await screen.findByText("الدور: manager")).toBeInTheDocument();
    const links = within(screen.getByRole("navigation", { name: "التنقّل" })).getAllByRole("link");
    expect(links.map((link) => link.textContent)).toEqual(
      ["المحادثة", "لوحة الشهر", "المصاريف", "الميزانيات", "الأهداف", "العائلة"]);
    expect(links.map((link) => link.getAttribute("href"))).toEqual(
      ["/chat", "/dashboard", "/expenses", "/budgets", "/goals", "/family"]);
    expect(screen.queryByText(/قريباً/)).not.toBeInTheDocument();
  });

  it("a member does not see the family page", async () => {
    open("member");
    expect(await screen.findByText("الدور: member")).toBeInTheDocument();
    const nav = screen.getByRole("navigation", { name: "التنقّل" });
    expect(within(nav).queryByRole("link", { name: "العائلة" })).not.toBeInTheDocument();
    expect(within(nav).getAllByRole("link")).toHaveLength(5);
  });
});
