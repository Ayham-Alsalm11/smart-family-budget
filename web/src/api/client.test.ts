/**
 * The API client (docs/ARCHITECTURE.md §8, §10): the token on every request, one Arabic message per error, and the
 * functions of the pages of step 9b.
 */
import { describe, expect, it, vi } from "vitest";

import { apiError, json, sent, stubFetch } from "../test/http";
import { getToken, saveToken } from "../auth/session";
import {
  API_URL, ApiError, cancelGoal, changeRole, createGoal, createInvite, deleteExpense, getBudgets, getExpenses, getGoals,
  getInvites, getMe, getMembers, getSummary, login, MESSAGES, removeMember, revokeInvite, sendMessage, setBudget,
  setUnauthorizedHandler, updateExpense, updateFamily,
} from "./client";

async function failure(call: () => Promise<unknown>): Promise<ApiError> {
  try {
    await call();
  } catch (error) {
    if (error instanceof ApiError) return error;
    throw error;
  }
  throw new Error("the request did not fail");
}

describe("the token", () => {
  it("is added to every request", async () => {
    saveToken("the-token");
    const fake = stubFetch(() => json(200, { reply: "تمام", steps: [], alerts: [], message_id: 1 }));
    await sendMessage("دفعت 5000 بنزين");
    const { url, init, body } = sent(fake, 0);
    expect(url).toBe(`${API_URL}/chat`);
    expect((init.headers as Record<string, string>).Authorization).toBe("Bearer the-token");
    expect(body).toEqual({ message: "دفعت 5000 بنزين" });
  });

  it("is not sent when there is none", async () => {
    const fake = stubFetch(() => json(200, { access_token: "x", token_type: "bearer", member: {} }));
    await login("abu.ahmad", "a-long-password");
    expect((sent(fake, 0).init.headers as Record<string, string>).Authorization).toBeUndefined();
  });
});

describe("error messages", () => {
  it.each([
    [403, "forbidden", "only a manager can create invites", MESSAGES.forbidden],
    [409, "conflict", "اسم المستخدم مأخوذ.", "اسم المستخدم مأخوذ."],
    [429, "locked", "", MESSAGES.locked],
    [503, "not_available", "المحادثة متوقفة", MESSAGES.unavailable],
  ])("%i gives its message", async (status, code, serverMessage, expected) => {
    saveToken("t");
    stubFetch(() => apiError(status, code, serverMessage));
    const error = await failure(getMe);
    expect(error.status).toBe(status);
    expect(error.message).toBe(expected);
  });

  it("422 names the missing fields in Arabic", async () => {
    stubFetch(() => apiError(422, "missing_fields", "username: Field required", ["username", "password"]));
    const error = await failure(() => login("", ""));
    expect(error.message).toBe("تحقّق من هذه الحقول: اسم المستخدم، كلمة المرور.");
    expect(error.fields).toEqual(["username", "password"]);
  });

  it("422 keeps the server's message when it is already Arabic", async () => {
    stubFetch(() => apiError(422, "invalid_args", "كلمة المرور 8 أحرف على الأقل.", ["password"]));
    expect((await failure(() => login("a", "b"))).message).toBe("كلمة المرور 8 أحرف على الأقل.");
  });

  it("429 keeps the server's waiting time", async () => {
    stubFetch(() => apiError(429, "locked", "حاول بعد 5 دقيقة."));
    expect((await failure(() => login("a", "b"))).message).toBe(`${MESSAGES.locked} حاول بعد 5 دقيقة.`);
  });

  it("a network failure says the server cannot be reached", async () => {
    vi.stubGlobal("fetch", vi.fn(() => Promise.reject(new TypeError("Failed to fetch"))));
    const error = await failure(getMe);
    expect(error.status).toBe(0);
    expect(error.message).toBe(MESSAGES.network);
  });
});

describe("401", () => {
  it("clears the token and opens the login page when a session ends", async () => {
    saveToken("expired");
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    stubFetch(() => apiError(401, "unauthorized", "invalid token"));
    const error = await failure(getMe);
    expect(error.message).toBe(MESSAGES.sessionOver);
    expect(getToken()).toBeNull();
    expect(handler).toHaveBeenCalledOnce();
  });

  it("on the login page it is a wrong password, not an ended session", async () => {
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    stubFetch(() => apiError(401, "unauthorized", "اسم المستخدم أو كلمة المرور غير صحيحة."));
    expect((await failure(() => login("abu.ahmad", "wrong-password"))).message).toBe(MESSAGES.badLogin);
    expect(handler).not.toHaveBeenCalled();
  });
});

describe("savings goals", () => {
  const goal = { id: 3, name: "براد", status: "active", target: 3000000, saved: 0, remaining: 3000000,
    deadline: "2027-03-31", months_left: 5, required_per_month: 600000, on_track: true, reached: false,
    currency: "SYP_OLD" };

  it("lists, creates and cancels through /goals", async () => {
    saveToken("t");
    const fake = stubFetch((_url, init) => {
      if (init.method === "POST") return json(201, goal);
      if (init.method === "DELETE") return json(200, { ...goal, status: "cancelled" });
      return json(200, { goals: [goal] });
    });
    expect(await getGoals()).toEqual([goal]);
    expect(sent(fake, 0).url).toBe(`${API_URL}/goals`);

    const made = await createGoal({ name: "براد", target_amount: 3000000, deadline: "2027-03" });
    expect(made.months_left).toBe(5);
    expect(sent(fake, 1).init.method).toBe("POST");
    expect(sent(fake, 1).body).toEqual({ name: "براد", target_amount: 3000000, deadline: "2027-03" });

    expect((await cancelGoal(3)).status).toBe("cancelled");
    expect(sent(fake, 2).url).toBe(`${API_URL}/goals/3`);
    expect(sent(fake, 2).init.method).toBe("DELETE");
  });

  it("a member creating a goal gets the manager-only message", async () => {
    saveToken("t");
    stubFetch(() => apiError(403, "forbidden", "only a manager can create savings goals"));
    const error = await failure(() => createGoal({ name: "رحلة", target_amount: 1000000, deadline: "2027-07" }));
    expect(error.message).toBe(MESSAGES.forbidden);
  });
});

describe("the paths of the step 9b pages", () => {
  it("sends each request to its path, with its method, body and filters", async () => {
    saveToken("t");
    const fake = stubFetch(() => json(200, { members: [], invites: [], expenses: [] }));
    await getSummary("2026-11");
    await getSummary();
    await getExpenses({ period: "2026-11", category: "صحة", member: "", limit: 50, offset: 0 });
    await updateExpense(7, { amount: 6000 });
    await deleteExpense(7);
    await getBudgets("2026-12");
    await setBudget({ category: "صحة", amount: 100000 });
    await getMembers();
    await changeRole(3, "manager");
    await removeMember(3);
    await createInvite("member");
    await getInvites();
    await revokeInvite(9);
    await updateFamily({ usd_rate: 120 });
    const calls = fake.mock.calls.map((_, n) => {
      const { url, init, body } = sent(fake, n);
      return [init.method ?? "GET", url.replace(API_URL, ""), body];
    });
    expect(calls).toEqual([
      ["GET", "/summary?month=2026-11", undefined],
      ["GET", "/summary", undefined],
      ["GET", `/expenses?period=2026-11&category=${encodeURIComponent("صحة")}&limit=50&offset=0`, undefined],
      ["PATCH", "/expenses/7", { amount: 6000 }],
      ["DELETE", "/expenses/7", undefined],
      ["GET", "/budgets?month=2026-12", undefined],
      ["PUT", "/budgets", { category: "صحة", amount: 100000 }],
      ["GET", "/members", undefined],
      ["PUT", "/members/3/role", { role: "manager" }],
      ["DELETE", "/members/3", undefined],
      ["POST", "/invites", { role: "member" }],
      ["GET", "/invites", undefined],
      ["DELETE", "/invites/9", undefined],
      ["PUT", "/family", { usd_rate: 120 }],
    ]);
  });

  it("a 409 keeps the server's own Arabic text", async () => {
    saveToken("t");
    stubFetch(() => apiError(409, "conflict", "لا يمكن إزالة آخر مسؤول نشط في العائلة."));
    const error = await failure(() => removeMember(1));
    expect(error.message).toBe("لا يمكن إزالة آخر مسؤول نشط في العائلة.");
  });
});
