/** Budgets and goals (docs/ARCHITECTURE.md §10, step 9b decisions D and E): everyone reads, only a manager changes. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { Goal } from "../api/client";
import { apiError, json, sent } from "../test/http";
import { openPage } from "../test/pages";
import BudgetsPage from "./BudgetsPage";
import GoalsPage from "./GoalsPage";

const BUDGETS = { month: "2026-12", currency: "SYP_OLD", budgets: [
  { category: "أكل وشرب", limit: 1000000, source: "income_percent" },
  { category: "ترفيه", limit: 250000, source: "recurring" },
  { category: "صحة", limit: 400000, source: "month" },
] };

const GOAL: Goal = { id: 3, name: "براد", status: "active", target: 3000000, saved: 750000, remaining: 2250000,
                     deadline: "2027-03-31", months_left: 4, required_per_month: 562500, on_track: false,
                     reached: false, currency: "SYP_OLD" };
const OLD: Goal = { ...GOAL, id: 2, name: "سيارة", status: "cancelled", required_per_month: null, months_left: 0 };

function calls(fake: ReturnType<typeof openPage>["fake"], method: string) {
  return fake.mock.calls.map((_, n) => sent(fake, n)).filter((call) => call.init.method === method);
}

describe("budgets", () => {
  it("everyone sees each limit and where it comes from, in words", async () => {
    openPage(<BudgetsPage />, "member", { "GET /budgets": json(200, BUDGETS) });
    const table = await screen.findByRole("table");
    const rows = within(table).getAllByRole("row").slice(1).map((row) => row.textContent);
    expect(rows).toEqual(["أكل وشرب1,000,000 ليرة قديمةنسبة من الدخل", "ترفيه250,000 ليرة قديمةكل شهر",
                          "صحة400,000 ليرة قديمةلهذا الشهر"]);
    expect(screen.queryByRole("button", { name: /تعديل/ })).not.toBeInTheDocument();
  });

  it("a manager sets a limit for every month, or for this month only", async () => {
    const { fake } = openPage(<BudgetsPage />, "manager", {
      "GET /budgets": json(200, BUDGETS),
      "PUT /budgets": (body) => json(200, { ...(body as object), monthly_limit: 300000, currency: "SYP_OLD" }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "تعديل حد ترفيه" }));
    let dialog = screen.getByRole("dialog", { name: "حد ترفيه" });
    const amount = within(dialog).getByLabelText("الحد الشهري");
    await userEvent.clear(amount);
    await userEvent.type(amount, "300000");
    await userEvent.click(within(dialog).getByRole("button", { name: "حفظ" }));
    await waitFor(() => expect(calls(fake, "PUT")).toHaveLength(1));
    expect(calls(fake, "PUT")[0].body).toEqual({ category: "ترفيه", amount: 300000, currency: "SYP_OLD" });

    await userEvent.click(await screen.findByRole("button", { name: "تعديل حد صحة" }));
    dialog = screen.getByRole("dialog", { name: "حد صحة" });
    await userEvent.click(within(dialog).getByLabelText(/هالشهر بس/));
    await userEvent.click(within(dialog).getByRole("button", { name: "حفظ" }));
    await waitFor(() => expect(calls(fake, "PUT")).toHaveLength(2));
    expect(calls(fake, "PUT")[1].body).toEqual({ category: "صحة", amount: 400000, currency: "SYP_OLD", month: "2026-12" });
  });
});

describe("goals", () => {
  it("everyone sees the progress the server computed", async () => {
    openPage(<GoalsPage />, "member", { "GET /goals": json(200, { goals: [GOAL, OLD] }) });
    const bar = await screen.findByRole("progressbar", { name: "براد" });
    expect(bar).toHaveAttribute("aria-valuenow", "25");
    const card = bar.closest("section")!;
    for (const text of ["750,000 من 3,000,000 ليرة قديمة", "2,250,000 ليرة قديمة", "562,500 ليرة قديمة",
                        "متأخر عن المسار", "نشط"]) {
      expect(within(card).getByText(text)).toBeInTheDocument();
    }
    expect(within(card).getByText("2027-03-31").closest("bdi")).toHaveAttribute("dir", "ltr");
    expect(screen.getByText("ملغى")).toBeInTheDocument();
    expect(screen.getByText("فات الموعد")).toBeInTheDocument();
    expect(screen.queryByText("هدف جديد")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /إلغاء هدف/ })).not.toBeInTheDocument();
  });

  it("a manager creates a goal with a YYYY-MM deadline, and is told when the deadline is badly written", async () => {
    const { fake } = openPage(<GoalsPage />, "manager", {
      "GET /goals": json(200, { goals: [] }), "POST /goals": json(201, GOAL),
    });
    expect(await screen.findByText("ما في أهداف بعد.")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("اسم الهدف"), "براد");
    await userEvent.type(screen.getByLabelText("المبلغ المستهدف"), "3000000");
    await userEvent.type(screen.getByLabelText(/الموعد/), "03/2027");
    await userEvent.click(screen.getByRole("button", { name: "أنشئ الهدف" }));
    expect(screen.getByText("اكتب الموعد بالشكل 2027-03 أو 2027-03-31.")).toBeInTheDocument();
    expect(calls(fake, "POST")).toHaveLength(0);

    await userEvent.clear(screen.getByLabelText(/الموعد/));
    await userEvent.type(screen.getByLabelText(/الموعد/), "2027-03");
    await userEvent.click(screen.getByRole("button", { name: "أنشئ الهدف" }));
    await waitFor(() => expect(calls(fake, "POST")).toHaveLength(1));
    expect(calls(fake, "POST")[0].body).toEqual({ name: "براد", target_amount: 3000000, deadline: "2027-03",
                                                  currency: "SYP_OLD" });
  });

  it("shows the server's refusal of a duplicate name", async () => {
    openPage(<GoalsPage />, "manager", {
      "GET /goals": json(200, { goals: [GOAL] }),
      "POST /goals": apiError(409, "conflict", "an active savings goal named 'براد' already exists"),
    });
    await screen.findByRole("progressbar");
    await userEvent.type(screen.getByLabelText("اسم الهدف"), "براد");
    await userEvent.type(screen.getByLabelText("المبلغ المستهدف"), "1000");
    await userEvent.type(screen.getByLabelText(/الموعد/), "2027-05-01");
    await userEvent.click(screen.getByRole("button", { name: "أنشئ الهدف" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("already exists");
  });

  it("a manager cancels a goal after confirming in the page", async () => {
    const { fake } = openPage(<GoalsPage />, "manager", {
      "GET /goals": json(200, { goals: [GOAL] }), "DELETE /goals/3": json(200, { ...GOAL, status: "cancelled" }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "إلغاء هدف براد" }));
    const question = screen.getByRole("alertdialog", { name: "بدك تلغي هالهدف؟" });
    await userEvent.click(within(question).getByRole("button", { name: "ألغِ الهدف" }));
    await waitFor(() => expect(calls(fake, "DELETE")).toHaveLength(1));
    expect(new URL(calls(fake, "DELETE")[0].url).pathname).toBe("/goals/3");
    await waitFor(() => expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument());
  });
});
