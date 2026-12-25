/**
 * The only file that talks to the backend (docs/ARCHITECTURE.md §8, §10, decision A): one function per path.
 *
 * Every request carries the token. The API's one error shape, {"error": {"code", "message", "fields"}}, becomes an
 * ApiError whose `message` is Arabic text for the user. A 401 on a request that carried a token means the session is
 * over: the token is cleared and the app goes back to the login page.
 */
import { clearToken, getToken } from "../auth/session";

/** The backend's address, from VITE_API_URL at build time (default http://localhost:8000), without a trailing slash. */
export const API_URL = (import.meta.env.VITE_API_URL || "http://localhost:8000").replace(/\/+$/, "");

export type Role = "manager" | "member";
export type Currency = "SYP_OLD" | "SYP_NEW" | "USD";

/** A member of the family, as the API returns it (never with the password). */
export interface Member {
  id: number;
  name: string;
  username: string;
  role: Role;
  is_active: boolean;
  created_at: string;
}

/** The family's settings; `usd_rate` is new Syrian pounds per dollar (§4), or null while a manager has not set it. */
export interface Family {
  id: number;
  name: string;
  monthly_income: number;
  base_currency: Currency;
  usd_rate: number | null;
}

/** The answer of login, registration and joining: the token and the member it belongs to. */
export interface LoginReply {
  access_token: string;
  token_type: string;
  member: Member;
}

/** GET /me: the logged-in member and their family. */
export interface Profile {
  member: Member;
  family: Family;
}

/** One tool call of a turn, as `/chat` returns it in `steps`. */
export interface Step {
  step: number;
  tool: string;
  arguments: unknown;
  status: string;
  latency_ms: number;
}

/** A budget alert after an expense: `warning` from 80 % of the limit, `over` from 100 %. */
export interface BudgetAlert {
  category: string;
  status: "warning" | "over";
  spent: number;
  limit: number;
  percent_used: number | null;
}

export type ActionStatus = "pending" | "confirmed" | "cancelled" | "expired";

/**
 * An edit or deletion waiting for the member's confirmation (§6.5). `status` comes with earlier messages
 * (GET /messages): a card whose action is no longer pending is shown disabled, with its outcome.
 */
export interface PendingAction {
  confirmation_id: number;
  action: "edit_expense" | "delete_expense";
  expense: {
    id: number;
    amount: number;
    currency: Currency;
    category: string;
    expense_date: string;
    description: string;
  };
  changes: Record<string, unknown> | null;
  status?: ActionStatus;
}

/**
 * POST /chat: the reply, the tool steps, budget alerts, the stored message id, and a card when confirmation is needed.
 */
export interface ChatReply {
  reply: string;
  steps: Step[];
  alerts: BudgetAlert[];
  message_id: number;
  pending_action?: PendingAction;
}

/** A message of GET /messages. A reply also carries what /chat returned with it: steps, alerts and its card. */
export interface StoredMessage {
  id: number;
  role: "user" | "assistant";
  content: string;
  tool_summary: string | null;
  created_at: string;
  steps?: Step[];
  alerts?: BudgetAlert[];
  pending_action?: PendingAction;
}

/**
 * What a confirm or cancel button returns. The server also writes the answer into the conversation: the member's
 * message (the button's label, id `message_id`), then `reply`, exactly as for «اي» or «لا» typed in the chat.
 */
export interface ActionResult {
  id: number;
  status: "confirmed" | "cancelled";
  action: PendingAction["action"];
  reply: string;
  message_id: number;
}

/**
 * A savings goal with its progress, computed by the server on every read (§7.2). Amounts are in the family's base
 * currency; `required_per_month` is null once the deadline has passed.
 */
export interface Goal {
  id: number;
  name: string;
  status: "active" | "done" | "cancelled";
  target: number;
  saved: number;
  remaining: number;
  deadline: string;
  months_left: number;
  required_per_month: number | null;
  on_track: boolean;
  reached: boolean;
  currency: Currency;
}

/** A new goal (managers only). `deadline` is YYYY-MM-DD, or YYYY-MM for the last day of that month. */
export interface NewGoal {
  name: string;
  target_amount: number;
  deadline: string;
  currency?: Currency;
}

/** A category of a month against its effective limit (check_budget). `percent_used` is null when the limit is 0. */
export interface BudgetRow {
  category: string;
  spent: number;
  limit: number;
  limit_source: BudgetSource;
  remaining: number;
  percent_used: number | null;
  status: "ok" | "warning" | "over";
}

/** A category spending clearly more than its usual (§7.2): month to date against the earlier months' average. */
export interface TrendAlert {
  category: string;
  spent: number;
  average: number;
  change_percent: number;
}

/** GET /summary: the month's report, its budget alerts, the active goals and the trend alerts (§8). */
export interface Summary {
  month: string;
  income: number;
  total: number;
  remaining: number;
  spent_percent: number | null;
  categories: BudgetRow[];
  alerts: BudgetAlert[];
  currency: Currency;
  goals: Goal[];
  trend_alerts: TrendAlert[];
}

/** An expense as GET /expenses returns it: the original amount and currency, and the amount in the base currency. */
export interface Expense {
  id: number;
  member_id: number;
  category: string;
  amount: number;
  currency: Currency;
  amount_base: number;
  rate_to_base: number;
  description: string;
  expense_date: string;
  goal_id: number | null;
  created_by_agent: boolean;
  embedded: boolean;
}

/**
 * The filters GET /expenses understands: `period` is a keyword (this_month …) or YYYY-MM; `start` and `end` a range;
 * `member` an id, username, name or "me", and a member may only name themselves.
 */
export interface ExpenseFilters {
  period?: string;
  start?: string;
  end?: string;
  category?: string;
  member?: string;
  limit?: number;
  offset?: number;
}

/** One page of expenses, with the period the filters resolved to (null without a period). */
export interface ExpenseList {
  period: { start: string; end: string } | null;
  expenses: Expense[];
  limit: number;
  offset: number;
}

/** PATCH /expenses/{id}: only the fields to change. */
export interface ExpenseChanges {
  amount?: number;
  category?: string;
  currency?: Currency;
  date?: string;
  description?: string;
}

/** Where a limit comes from: this month only, every month, or the income × the category's percentage. */
export type BudgetSource = "month" | "recurring" | "income_percent";

/** GET /budgets: the effective limit of each category for `month`, and where it comes from. */
export interface BudgetsReply {
  month: string;
  currency: Currency;
  budgets: { category: string; limit: number; source: BudgetSource }[];
}

/** PUT /budgets: without `month` the limit applies to every month. */
export interface BudgetInput {
  category: string;
  amount: number;
  month?: string;
  currency?: Currency;
}

/** An invite code (managers only), valid until `expires_at`. */
export interface Invite {
  id: number;
  code: string;
  role: Role;
  created_by: number;
  expires_at: string;
}

/** PUT /family: only the settings to change (managers only). */
export interface FamilyChanges {
  name?: string;
  monthly_income?: number;
  base_currency?: Currency;
  usd_rate?: number;
}

/** POST /auth/register-family: the new family and its first member, the manager. */
export interface RegisterFamilyInput {
  family_name: string;
  monthly_income: number;
  base_currency: Currency;
  name: string;
  username: string;
  password: string;
}

/** POST /auth/join: an invite code and the new member's account. */
export interface JoinInput {
  code: string;
  name: string;
  username: string;
  password: string;
}

/** The Arabic texts shown for errors that have no message of their own from the server. */
export const MESSAGES = {
  network: "تعذّر الاتصال بالخادم.",
  sessionOver: "انتهت جلستك، سجّل الدخول من جديد.",
  badLogin: "اسم المستخدم أو كلمة المرور غير صحيحة.",
  forbidden: "هذه المعلومة متاحة لمسؤول العائلة فقط.",
  locked: "تم قفل الدخول مؤقتاً.",
  unavailable: "المساعد متوقف حالياً.",
  unexpected: "حدث خطأ غير متوقع، حاول مرة أخرى.",
};

/** Arabic names of the request fields, for a 422 whose server message is not already Arabic. */
const FIELD_NAMES: Record<string, string> = {
  family_name: "اسم العائلة",
  monthly_income: "الدخل الشهري",
  base_currency: "عملة الأساس",
  name: "الاسم الظاهر",
  username: "اسم المستخدم",
  password: "كلمة المرور",
  code: "كود الدعوة",
  message: "الرسالة",
  amount: "المبلغ",
  category: "الفئة",
  currency: "العملة",
  date: "التاريخ",
  description: "الوصف",
  month: "الشهر",
  target_amount: "المبلغ المستهدف",
  deadline: "الموعد",
  usd_rate: "سعر الدولار",
  role: "الدور",
};

const ARABIC = /[؀-ۿ]/;

/**
 * An API failure: the HTTP `status` (0 when the server could not be reached), the error `code`, the request `fields` at
 * fault, and `message`, the Arabic text the user sees.
 */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly fields: string[];
  /** The server's own text, kept apart from the user's message: the confirmation card reads it (409). */
  readonly serverMessage: string;

  constructor(status: number, code: string, message: string, fields: string[] = [], serverMessage = "") {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.fields = fields;
    this.serverMessage = serverMessage;
  }
}

/**
 * The Arabic text for an error, from its status: the server's text when it is Arabic, otherwise a fixed message (a 422
 * names the fields at fault).
 */
export function userMessage(status: number, serverMessage: string, fields: string[], withToken: boolean): string {
  const arabic = ARABIC.test(serverMessage) ? serverMessage : "";
  switch (status) {
    case 0:
      return MESSAGES.network;
    case 401:
      return withToken ? MESSAGES.sessionOver : arabic || MESSAGES.badLogin;
    case 403:
      return MESSAGES.forbidden;
    case 409:
      return serverMessage || MESSAGES.unexpected;
    case 422: {
      if (arabic) return arabic;
      const names = fields.map((field) => FIELD_NAMES[field] ?? field);
      return names.length ? `تحقّق من هذه الحقول: ${names.join("، ")}.` : "بعض الحقول ناقصة أو غير صحيحة.";
    }
    case 429:
      return arabic ? `${MESSAGES.locked} ${arabic}` : MESSAGES.locked;
    case 503:
      return MESSAGES.unavailable;
    default:
      return arabic || MESSAGES.unexpected;
  }
}

let onUnauthorized: () => void = () => {};

/** The app sets this once, to go back to the login page when a session ends. */
export function setUnauthorizedHandler(handler: () => void): void {
  onUnauthorized = handler;
}

interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
}

/**
 * Sends one request with the token and JSON body, and resolves with the parsed JSON. Rejects with ApiError: status 0 on
 * a network failure, otherwise the server's status and error. A 401 on a request with a token also clears the token and
 * calls the unauthorized handler.
 */
async function request<T>(path: string, { method = "GET", body }: RequestOptions = {}): Promise<T> {
  const token = getToken();
  const headers: Record<string, string> = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (token) headers.Authorization = `Bearer ${token}`;

  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "network", MESSAGES.network);
  }

  const data = await response.json().catch(() => null);
  if (response.ok) return data as T;

  const error = (data && typeof data === "object" && "error" in data ? data.error : {}) as {
    code?: string;
    message?: string;
    fields?: string[];
  };
  const serverMessage = error.message ?? "";
  const fields = error.fields ?? [];
  if (response.status === 401 && token) {
    clearToken();
    onUnauthorized();
  }
  throw new ApiError(response.status, error.code ?? "error", userMessage(response.status, serverMessage, fields, Boolean(token)),
    fields, serverMessage);
}

/** Creates a family and its manager; resolves with the token. Rejects with ApiError, as every function here. */
export function registerFamily(input: RegisterFamilyInput): Promise<LoginReply> {
  return request("/auth/register-family", { method: "POST", body: input });
}

/** Joins a family with an invite code; resolves with the token. Rejects with ApiError, as every function here. */
export function joinFamily(input: JoinInput): Promise<LoginReply> {
  return request("/auth/join", { method: "POST", body: input });
}

/**
 * Logs in; resolves with the token (a wrong password is a 401 with badLogin). Rejects with ApiError, as every function
 * here.
 */
export function login(username: string, password: string): Promise<LoginReply> {
  return request("/auth/login", { method: "POST", body: { username, password } });
}

/** The logged-in member and family. Rejects with ApiError, as every function here. */
export function getMe(): Promise<Profile> {
  return request("/me");
}

/** Sends one chat message to the agent and resolves with its reply. Rejects with ApiError, as every function here. */
export function sendMessage(message: string): Promise<ChatReply> {
  return request("/chat", { method: "POST", body: { message } });
}

/**
 * The newest `limit` messages of the member's conversation, oldest first. Rejects with ApiError, as every function
 * here.
 */
export async function getMessages(limit = 50): Promise<StoredMessage[]> {
  const data = await request<{ messages: StoredMessage[] }>(`/messages?limit=${limit}`);
  return data.messages;
}

/**
 * Confirms a pending edit or deletion (a 409 when it is no longer pending). Rejects with ApiError, as every function
 * here.
 */
export function confirmAction(id: number): Promise<ActionResult> {
  return request(`/actions/${id}/confirm`, { method: "POST" });
}

/**
 * Cancels a pending edit or deletion (a 409 when it is no longer pending). Rejects with ApiError, as every function
 * here.
 */
export function cancelAction(id: number): Promise<ActionResult> {
  return request(`/actions/${id}/cancel`, { method: "POST" });
}

/** `?a=1&b=2` from the values that are set; empty when none is. */
function query(values: Record<string, string | number | undefined>): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(values)) {
    if (value !== undefined && value !== "") params.set(key, String(value));
  }
  const text = params.toString();
  return text ? `?${text}` : "";
}

/** The dashboard of `month` (YYYY-MM; this month when omitted). Rejects with ApiError, as every function here. */
export function getSummary(month?: string): Promise<Summary> {
  return request(`/summary${query({ month })}`);
}

/** The expenses matching `filters`, newest first. Rejects with ApiError, as every function here. */
export function getExpenses(filters: ExpenseFilters = {}): Promise<ExpenseList> {
  return request(`/expenses${query({ ...filters })}`);
}

/**
 * Changes an expense directly (the page's form, no confirmation card). Rejects with ApiError, as every function here.
 */
export function updateExpense(id: number, changes: ExpenseChanges): Promise<Expense> {
  return request(`/expenses/${id}`, { method: "PATCH", body: changes });
}

/** Deletes an expense directly and resolves with what it was. Rejects with ApiError, as every function here. */
export function deleteExpense(id: number): Promise<Expense> {
  return request(`/expenses/${id}`, { method: "DELETE" });
}

/** The effective limits of `month` (this month when omitted). Rejects with ApiError, as every function here. */
export function getBudgets(month?: string): Promise<BudgetsReply> {
  return request(`/budgets${query({ month })}`);
}

/**
 * Sets a category's limit, for one month or every month (managers only). Rejects with ApiError, as every function here.
 */
export function setBudget(input: BudgetInput): Promise<{ category: string; month: string | null; monthly_limit: number; currency: Currency }> {
  return request("/budgets", { method: "PUT", body: input });
}

/** Every member of the family (managers only). Rejects with ApiError, as every function here. */
export async function getMembers(): Promise<Member[]> {
  const data = await request<{ members: Member[] }>("/members");
  return data.members;
}

/** Makes a member a manager or a member (managers only). Rejects with ApiError, as every function here. */
export function changeRole(id: number, role: Role): Promise<Member> {
  return request(`/members/${id}/role`, { method: "PUT", body: { role } });
}

/**
 * Stops the member: nothing is deleted, and their expenses stay in every total (§5). Rejects with ApiError, as every
 * function here.
 */
export function removeMember(id: number): Promise<Member> {
  return request(`/members/${id}`, { method: "DELETE" });
}

/** A new invite code for `role` (managers only). Rejects with ApiError, as every function here. */
export function createInvite(role: Role): Promise<Invite> {
  return request("/invites", { method: "POST", body: { role } });
}

/** The family's open invites (managers only). Rejects with ApiError, as every function here. */
export async function getInvites(): Promise<Invite[]> {
  const data = await request<{ invites: Invite[] }>("/invites");
  return data.invites;
}

/** Revokes an invite before it is used (managers only). Rejects with ApiError, as every function here. */
export function revokeInvite(id: number): Promise<{ id: number; revoked: boolean }> {
  return request(`/invites/${id}`, { method: "DELETE" });
}

/** Changes the family's settings (managers only). Rejects with ApiError, as every function here. */
export function updateFamily(changes: FamilyChanges): Promise<Family> {
  return request("/family", { method: "PUT", body: changes });
}

/** Every goal of the family, active ones first. Rejects with ApiError, as every function here. */
export async function getGoals(): Promise<Goal[]> {
  const data = await request<{ goals: Goal[] }>("/goals");
  return data.goals;
}

/** Creates a savings goal (managers only). Rejects with ApiError, as every function here. */
export function createGoal(goal: NewGoal): Promise<Goal> {
  return request("/goals", { method: "POST", body: goal });
}

/**
 * Cancels the goal: nothing is deleted, and its savings stay recorded. Rejects with ApiError, as every function here.
 */
export function cancelGoal(id: number): Promise<Goal> {
  return request(`/goals/${id}`, { method: "DELETE" });
}
