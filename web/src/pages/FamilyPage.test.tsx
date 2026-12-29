/** صفحة العائلة (docs/ARCHITECTURE.md §5 و§10، القرار F في الخطوة 9b): مخفية عن العضو، والدعوات، ونصوص 409. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { apiError, json, sent } from "../test/http";
import { openPage } from "../test/pages";
import FamilyPage from "./FamilyPage";

const MEMBERS = [
  { id: 1, name: "أبو سامر", username: "manager", role: "manager", is_active: true, created_at: "" },
  { id: 2, name: "أم سامر", username: "member", role: "member", is_active: true, created_at: "" },
  { id: 4, name: "سامر", username: "samer", role: "member", is_active: false, created_at: "" },
];
const INVITE = { id: 9, code: "K7MX2QPA", role: "member", created_by: 1, expires_at: "2026-12-20T10:00:00+00:00" };
const FAMILY = { id: 1, name: "عائلة سامر", monthly_income: 5000000, base_currency: "SYP_OLD", usd_rate: 120 };

function manager(extra: Record<string, Parameters<typeof openPage>[2][string]> = {}) {
  return openPage(<FamilyPage />, "manager", {
    "GET /members": json(200, { members: MEMBERS }), "GET /invites": json(200, { invites: [] }), ...extra,
  });
}

function calls(fake: ReturnType<typeof openPage>["fake"], method: string) {
  return fake.mock.calls.map((_, n) => sent(fake, n)).filter((call) => call.init.method === method)
    .map((call) => [new URL(call.url).pathname, call.body]);
}

describe("family page", () => {
  it("is closed to a member, without asking the server anything", () => {
    const { fake } = openPage(<FamilyPage />, "member", {});
    expect(screen.getByRole("alert")).toHaveTextContent("هذه الصفحة لمسؤول العائلة فقط.");
    expect(fake).not.toHaveBeenCalled();
  });

  it("lists the members, changes a role, and marks a stopped account", async () => {
    const { fake } = manager({ "PUT /members/2/role": json(200, { ...MEMBERS[1], role: "manager" }) });
    expect(await screen.findByText("أم سامر")).toBeInTheDocument();
    expect(screen.getByText("موقوف")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "إزالة سامر" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "اجعل أم سامر مسؤولاً" }));
    await waitFor(() => expect(calls(fake, "PUT")).toEqual([["/members/2/role", { role: "manager" }]]));
  });

  it("asks in the page before removing, and shows the server's 409 as it is", async () => {
    const { fake } = manager({
      "DELETE /members/1": apiError(409, "conflict", "لا يمكن إزالة آخر مسؤول نشط في العائلة."),
    });
    await userEvent.click(await screen.findByRole("button", { name: "إزالة أبو سامر" }));
    const question = screen.getByRole("alertdialog", { name: "بدك توقف حساب أبو سامر؟" });
    await userEvent.click(within(question).getByRole("button", { name: "أوقف الحساب" }));
    expect(await within(question).findByRole("alert")).toHaveTextContent("لا يمكن إزالة آخر مسؤول نشط في العائلة.");
    expect(calls(fake, "DELETE")).toEqual([["/members/1", undefined]]);
  });

  it("creates an invite with a role, shows the code large and copies it", async () => {
    const user = userEvent.setup();  // مع حافظة نسخ (clipboard)، وهي غير موجودة في jsdom
    const { fake } = manager({
      "POST /invites": json(201, { ...INVITE, role: "manager" }),
      "GET /invites": json(200, { invites: [INVITE] }),
      "DELETE /invites/9": json(200, { id: 9, revoked: true }),
    });
    await screen.findByText("K7MX2QPA");
    await user.selectOptions(screen.getByLabelText("الدور"), "مسؤول");
    await user.click(screen.getByRole("button", { name: "أنشئ دعوة" }));
    const box = await screen.findByRole("group", { name: "كود الدعوة الجديد" });
    expect(within(box).getByTestId("invite-code")).toHaveTextContent("K7MX2QPA");
    expect(within(box).getByText(/مسؤول/)).toBeInTheDocument();
    expect(calls(fake, "POST")).toEqual([["/invites", { role: "manager" }]]);
    await user.click(within(box).getByRole("button", { name: "انسخ الكود" }));
    expect(await within(box).findByRole("button", { name: "تم النسخ ✅" })).toBeInTheDocument();
    expect(await navigator.clipboard.readText()).toBe("K7MX2QPA");

    await user.click(screen.getByRole("button", { name: "ألغِ الدعوة K7MX2QPA" }));
    await waitFor(() => expect(calls(fake, "DELETE")).toEqual([["/invites/9", undefined]]));
  });

  it("saves the family settings, and shows the server's 409 about the base currency as it is", async () => {
    const { fake, reload } = manager({
      "PUT /family": (body) => ((body as { base_currency?: string }).base_currency
        ? apiError(409, "conflict", "لا يمكن تغيير عملة الأساس لأن للعائلة مصاريف مسجّلة.")
        : json(200, { ...FAMILY, ...(body as object) })),
    });
    await screen.findByText("أم سامر");
    await userEvent.selectOptions(screen.getByLabelText("عملة الأساس"), "ليرة جديدة");
    await userEvent.click(screen.getByRole("button", { name: "حفظ" }));
    expect(await screen.findByText("لا يمكن تغيير عملة الأساس لأن للعائلة مصاريف مسجّلة.")).toBeInTheDocument();
    expect(calls(fake, "PUT")).toEqual([["/family", { base_currency: "SYP_NEW" }]]);
    expect(reload).not.toHaveBeenCalled();

    await userEvent.selectOptions(screen.getByLabelText("عملة الأساس"), "ليرة قديمة");
    const rate = screen.getByLabelText(/سعر الدولار/);
    await userEvent.clear(rate);
    await userEvent.type(rate, "125");
    await userEvent.click(screen.getByRole("button", { name: "حفظ" }));
    expect(await screen.findByText("تم الحفظ ✅")).toBeInTheDocument();
    expect(calls(fake, "PUT").at(-1)).toEqual(["/family", { usd_rate: 125 }]);
    expect(reload).toHaveBeenCalled();
  });
});
