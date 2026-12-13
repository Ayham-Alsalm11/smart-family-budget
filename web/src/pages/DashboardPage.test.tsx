/** The month dashboard (docs/ARCHITECTURE.md §10, step 9b decision B): the month, the figures, colours, alerts, goals. */
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";

import type { BudgetRow, Summary } from "../api/client";
import { saveToken } from "../auth/session";
import { json, sent, stubFetch } from "../test/http";
import DashboardPage, { barColour } from "./DashboardPage";

function row(category: string, spent: number, limit: number, percent: number | null,
             status: BudgetRow["status"] = "ok", source: BudgetRow["limit_source"] = "income_percent"): BudgetRow {
  return { category, spent, limit, limit_source: source, remaining: limit - spent, percent_used: percent, status };
}

const SUMMARY: Summary = {
  month: "2026-12", income: 5000000, total: 1650000, remaining: 3350000, spent_percent: 33, currency: "SYP_OLD",
  categories: [
    row("أكل وشرب", 500000, 1000000, 50), row("بنزين ومواصلات", 637500, 750000, 85, "warning"),
    row("ترفيه", 300000, 250000, 120, "over"), row("هدايا ومناسبات", 212500, 0, null, "over", "month"),
    row("صحة", 0, 250000, 0),
  ],
  alerts: [{ category: "بنزين ومواصلات", status: "warning", spent: 637500, limit: 750000, percent_used: 85 }],
  trend_alerts: [{ category: "ترفيه", spent: 300000, average: 150000, change_percent: 100 }],
  goals: [{ id: 1, name: "براد", status: "active", target: 3000000, saved: 750000, remaining: 2250000,
            deadline: "2027-03-31", months_left: 4, required_per_month: 562500, on_track: true, reached: false,
            currency: "SYP_OLD" }],
};

function open(reply: (url: string) => Summary = () => SUMMARY) {
  saveToken("t");
  const fake = stubFetch((url) => json(200, reply(url)));
  render(<MemoryRouter><DashboardPage /></MemoryRouter>);
  return fake;
}

describe("month dashboard", () => {
  it("starts on the server's current month and shows the three figures", async () => {
    const fake = open();
    expect(await screen.findByText("الدخل")).toBeInTheDocument();
    expect(sent(fake, 0).url).toMatch(/\/summary$/);
    expect(screen.getByLabelText("الشهر")).toHaveValue("2026-12");
    expect(screen.getByText("5,000,000")).toBeInTheDocument();
    expect(screen.getByText("1,650,000")).toBeInTheDocument();
    expect(screen.getByText("3,350,000")).toBeInTheDocument();
    expect(screen.getAllByText("ليرة قديمة")).toHaveLength(3);
  });

  it("asks for another month when it is picked", async () => {
    const fake = open((url) => ({ ...SUMMARY, month: url.includes("month=") ? "2026-11" : "2026-12" }));
    const picker = await screen.findByLabelText("الشهر");
    fireEvent.change(picker, { target: { value: "2026-11" } });  // jsdom cannot type into a month input
    await screen.findByDisplayValue("2026-11");
    expect(fake.mock.calls.some((_, n) => sent(fake, n).url.endsWith("/summary?month=2026-11"))).toBe(true);
  });

  it("colours each category by its share of the limit, and shows no share without a limit", async () => {
    open();
    const list = await screen.findByRole("list", { name: "الفئات" });
    const colours = within(list).getAllByRole("listitem").map((item) => [item.textContent, item.dataset.colour]);
    expect(colours).toEqual([
      ["أكل وشرب500,000 من 1,000,000 (50%)", "#0f766e"],
      ["بنزين ومواصلات637,500 من 750,000 (85%)", "#d97706"],
      ["ترفيه300,000 من 250,000 (120%)", "#dc2626"],
      ["هدايا ومناسبات212,500 من 0", "#94a3b8"],
    ]);
    expect(screen.getByText(/1 فئات بلا مصروف/)).toBeInTheDocument();
    expect(barColour(row("x", 79, 100, 79.9))).toBe("#0f766e");
    expect(barColour(row("x", 80, 100, 80))).toBe("#d97706");
    expect(barColour(row("x", 100, 100, 100))).toBe("#dc2626");
  });

  it("shows the budget alerts as bars and the trend alerts in words", async () => {
    open();
    const alerts = await screen.findByRole("region", { name: "التنبيهات" });
    expect(within(alerts).getByText(/اقتربتم من حد ميزانية بنزين ومواصلات/)).toBeInTheDocument();
    expect(within(alerts).getByText("صرف ترفيه هالشهر أعلى بـ 100% من المعتاد")).toBeInTheDocument();
  });

  it("shows each active goal with its progress and deadline", async () => {
    open();
    const bar = await screen.findByRole("progressbar", { name: "براد" });
    expect(bar).toHaveAttribute("aria-valuenow", "25");
    expect(screen.getByText(/750,000 من 3,000,000 ليرة قديمة/)).toBeInTheDocument();
    expect(screen.getByText("2027-03-31").closest("bdi")).toHaveAttribute("dir", "ltr");
  });

  it("is friendly for a month without expenses", async () => {
    open(() => ({ ...SUMMARY, total: 0, remaining: 5000000, categories: [], alerts: [], trend_alerts: [], goals: [] }));
    expect(await screen.findByText("ما في مصاريف مسجّلة بهالشهر.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "المحادثة" })).toHaveAttribute("href", "/chat");
    expect(screen.queryByRole("list", { name: "الفئات" })).not.toBeInTheDocument();
  });
});
