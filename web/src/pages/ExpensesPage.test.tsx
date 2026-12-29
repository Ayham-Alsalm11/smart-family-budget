/** جدول المصاريف (docs/ARCHITECTURE.md §10، القرار C في الخطوة 9b): المرشحات، والتعديل، والحذف داخل الصفحة، والأدوار. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { Expense } from "../api/client";
import { apiError, json, sent } from "../test/http";
import { openPage } from "../test/pages";
import ExpensesPage from "./ExpensesPage";

function expense(id: number, member_id: number, amount: number, category: string, description = ""): Expense {
  return { id, member_id, category, amount, currency: "SYP_OLD", amount_base: amount, rate_to_base: 1, description,
           expense_date: "2026-12-10", goal_id: null, created_by_agent: true, embedded: true };
}

const ROWS = [expense(7, 2, 95000, "أكل وشرب", "خضرة"), expense(6, 1, 250000, "بنزين ومواصلات", "بنزين")];
const MEMBERS = [{ id: 1, name: "أبو سامر", username: "manager", role: "manager", is_active: true, created_at: "" },
                 { id: 2, name: "أم سامر", username: "member", role: "member", is_active: true, created_at: "" }];

function list(rows = ROWS) {
  return json(200, { period: null, expenses: rows, limit: 50, offset: 0 });
}

function requests(fake: ReturnType<typeof openPage>["fake"], prefix: string) {
  return fake.mock.calls.map((_, n) => sent(fake, n)).filter((call) => new URL(call.url).pathname === prefix)
    .map((call) => new URL(call.url).search);
}

describe("expenses table", () => {
  it("a manager sees every member's expenses with their names, and the note about adding in the chat", async () => {
    const { fake } = openPage(<ExpensesPage />, "manager", { "GET /expenses": list(), "GET /members": json(200, { members: MEMBERS }) });
    const table = await screen.findByRole("table");
    expect(within(table).getAllByRole("row")).toHaveLength(3);
    await waitFor(() => expect(within(table).getByText("أم سامر")).toBeInTheDocument());
    expect(within(table).getAllByText("2026-12-10")[0].closest("bdi")).toHaveAttribute("dir", "ltr");
    expect(within(table).getByText("95,000 ليرة قديمة")).toBeInTheDocument();
    expect(screen.getByText(/لإضافة مصروف اكتبه في/)).toBeInTheDocument();
    expect(requests(fake, "/expenses")[0]).toBe("?period=this_month&limit=50&offset=0");
  });

  it("sends the filters the path supports", async () => {
    const { fake } = openPage(<ExpensesPage />, "manager", { "GET /expenses": list(), "GET /members": json(200, { members: MEMBERS }) });
    await screen.findByRole("table");
    await userEvent.selectOptions(screen.getByLabelText("الفئة"), "صحة");
    await userEvent.selectOptions(await screen.findByLabelText("العضو"), "أم سامر");
    await userEvent.selectOptions(screen.getByLabelText("الفترة"), "كل المصاريف");
    await waitFor(() => expect(requests(fake, "/expenses").at(-1)).toBe(
      `?category=${encodeURIComponent("صحة")}&member=2&limit=50&offset=0`));
  });

  it("a member gets no member filter and no member column", async () => {
    const { fake } = openPage(<ExpensesPage />, "member", { "GET /expenses": list([ROWS[0]]) });
    const table = await screen.findByRole("table");
    expect(screen.queryByLabelText("العضو")).not.toBeInTheDocument();
    expect(within(table).queryByText("العضو")).not.toBeInTheDocument();
    expect(requests(fake, "/members")).toEqual([]);
  });

  it("edits a row and sends only what changed", async () => {
    const { fake } = openPage(<ExpensesPage />, "manager", {
      "GET /expenses": list(), "GET /members": json(200, { members: MEMBERS }),
      "PATCH /expenses/7": (body) => json(200, { ...ROWS[0], ...(body as object) }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "تعديل أكل وشرب 95,000" }));
    const dialog = screen.getByRole("dialog", { name: "تعديل المصروف" });
    const amount = within(dialog).getByLabelText("المبلغ");
    await userEvent.clear(amount);
    await userEvent.type(amount, "99000");
    await userEvent.click(within(dialog).getByRole("button", { name: "حفظ" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    const patch = fake.mock.calls.map((_, n) => sent(fake, n)).find((call) => call.init.method === "PATCH");
    expect(patch?.body).toEqual({ amount: 99000 });
    expect(screen.getByText("99,000 ليرة قديمة")).toBeInTheDocument();
  });

  it("asks inside the page before deleting, and deletes only on yes", async () => {
    const { fake } = openPage(<ExpensesPage />, "manager", {
      "GET /expenses": list(), "GET /members": json(200, { members: MEMBERS }), "DELETE /expenses/6": json(200, ROWS[1]),
    });
    await userEvent.click(await screen.findByRole("button", { name: "حذف بنزين ومواصلات 250,000" }));
    let question = screen.getByRole("alertdialog", { name: "بدك تحذف هالمصروف؟" });
    expect(question).toHaveTextContent("250,000 ليرة قديمة · بنزين ومواصلات · بنزين");
    await userEvent.click(within(question).getByRole("button", { name: "إلغاء" }));
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(fake.mock.calls.some((_, n) => sent(fake, n).init.method === "DELETE")).toBe(false);

    await userEvent.click(screen.getByRole("button", { name: "حذف بنزين ومواصلات 250,000" }));
    question = screen.getByRole("alertdialog");
    await userEvent.click(within(question).getByRole("button", { name: "احذف" }));
    await waitFor(() => expect(screen.queryByText("250,000 ليرة قديمة")).not.toBeInTheDocument());
    expect(screen.getAllByRole("row")).toHaveLength(2);
  });

  it("shows the server's refusal in the dialog", async () => {
    openPage(<ExpensesPage />, "member", {
      "GET /expenses": list([ROWS[0]]), "DELETE /expenses/7": apiError(404, "not_found", "expense #7 not found"),
    });
    await userEvent.click(await screen.findByRole("button", { name: "حذف أكل وشرب 95,000" }));
    await userEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "احذف" }));
    expect(await within(screen.getByRole("alertdialog")).findByRole("alert")).toBeInTheDocument();
    expect(screen.getByText("95,000 ليرة قديمة")).toBeInTheDocument();
  });

  it("says so when nothing matches", async () => {
    openPage(<ExpensesPage />, "member", { "GET /expenses": list([]) });
    expect(await screen.findByText("ما في مصاريف بهالفلاتر.")).toBeInTheDocument();
  });
});
