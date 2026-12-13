/**
 * The three fixes of the student's trial (docs/ARCHITECTURE.md §10, step 9b decision G): one currency name everywhere,
 * dates kept left to right, and Arabic arguments in a font that joins the letters.
 */
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import AgentSteps from "./AgentSteps";
import ConfirmationCard from "./ConfirmationCard";
import DateText from "./DateText";
import { currencyName, formatDate, formatMoney, isolateDates } from "./format";
import MarkdownText from "./MarkdownText";

const LRI = "⁦";
const PDI = "⁩";

describe("one currency name, as the server writes it", () => {
  it("names each currency the same way everywhere", () => {
    expect([currencyName("SYP_OLD"), currencyName("SYP_NEW"), currencyName("USD")]).toEqual([
      "ليرة قديمة", "ليرة جديدة", "دولار"]);
    expect(currencyName("EUR")).toBe("EUR");
    expect(formatMoney(1250000, "SYP_OLD")).toBe("1,250,000 ليرة قديمة");
  });

  it("the confirmation card uses it, like the server's preview text above it", () => {
    render(<ConfirmationCard pending={{ confirmation_id: 1, action: "edit_expense", changes: { currency: "SYP_NEW" },
      expense: { id: 1, amount: 5000, currency: "USD", category: "صحة", expense_date: "2026-11-17", description: "" } }} />);
    expect(screen.getByText(/5,000 دولار · صحة/)).toBeInTheDocument();
    expect(screen.getByText(/العملة ← ليرة جديدة/)).toBeInTheDocument();
  });
});

describe("dates stay YYYY-MM-DD, left to right", () => {
  it("isolates dates inside right-to-left text, once", () => {
    expect(isolateDates("حذفت: 5,000 · 2026-11-17")).toBe(`حذفت: 5,000 · ${LRI}2026-11-17${PDI}`);
    expect(isolateDates("شهر 2026-10 وشهر 2026-11")).toBe(`شهر ${LRI}2026-10${PDI} وشهر ${LRI}2026-11${PDI}`);
    expect(isolateDates(isolateDates("2026-11-17"))).toBe(`${LRI}2026-11-17${PDI}`);
    expect(isolateDates("صرفنا 150,000 و20000")).toBe("صرفنا 150,000 و20000");
  });

  it("an agent reply keeps its date in order", () => {
    render(<MarkdownText text={"تم ✅ حذفت: 5,000 ليرة قديمة · بنزين · 2026-11-17"} />);
    expect(screen.getByText(/حذفت/).textContent).toContain(`${LRI}2026-11-17${PDI}`);
  });

  it("a date element is isolated left to right and cut to the day", () => {
    render(<p>انتهى <DateText value="2026-11-17T10:00:05+00:00" /></p>);
    const date = screen.getByText("2026-11-17");
    expect(date.tagName).toBe("BDI");
    expect(date).toHaveAttribute("dir", "ltr");
    expect(formatDate("2026-11-17")).toBe("2026-11-17");
  });

  it("the card's own date and a changed date are isolated", () => {
    render(<ConfirmationCard pending={{ confirmation_id: 1, action: "edit_expense", changes: { date: "2026-11-01" },
      expense: { id: 1, amount: 5000, currency: "SYP_OLD", category: "صحة", expense_date: "2026-11-17", description: "" } }} />);
    for (const day of ["2026-11-17", "2026-11-01"]) {
      expect(screen.getByText(day).closest("bdi")).toHaveAttribute("dir", "ltr");
    }
  });
});

describe("Arabic in the agent-steps panel", () => {
  it("shows the arguments left to right, in the Arabic font, not a monospace one", async () => {
    render(<AgentSteps steps={[{ step: 1, tool: "add_expense", arguments: { category: "بنزين ومواصلات",
      description: "بنزين" }, status: "ok", latency_ms: 12 }]} />);
    await userEvent.click(screen.getByRole("button", { name: /خطوات الوكيل/ }));
    const json = screen.getByText(/"description":"بنزين"/);
    expect(json.tagName).toBe("PRE");
    expect(json).toHaveAttribute("dir", "ltr");
    expect(json).toHaveClass("font-sans");
    expect(json).not.toHaveClass("font-mono");
    expect(json).not.toHaveClass("break-all");
  });
});
