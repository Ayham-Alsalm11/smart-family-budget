/**
 * الملف الوحيد الذي يتحدث مع الخادم (docs/ARCHITECTURE.md §8 و§10، القرار A): دالة لكل مسار.
 *
 * يحمل كل طلب رمز الدخول (token). ويصير شكل الخطأ الموحد في الـ API، {"error": {"code", "message", "fields"}}، كائن
 * ApiError تكون `message` فيه نصاً عربياً للمستخدم. وخطأ 401 على طلب حمل رمزاً يعني أن الجلسة انتهت: يُمسح الرمز
 * ويعود التطبيق إلى صفحة الدخول.
 */
import { clearToken, getToken } from "../auth/session";

/** عنوان الخادم، من VITE_API_URL وقت البناء (الافتراضي http://localhost:8000)، بلا شرطة مائلة في آخره. */
export const API_URL = (import.meta.env.VITE_API_URL || "http://localhost:8000").replace(/\/+$/, "");

export type Role = "manager" | "member";
export type Currency = "SYP_OLD" | "SYP_NEW" | "USD";

/** عضو في العائلة كما يعيده الـ API (بلا كلمة السر أبداً). */
export interface Member {
  id: number;
  name: string;
  username: string;
  role: Role;
  is_active: boolean;
  created_at: string;
}

/** إعدادات العائلة. `usd_rate` هو عدد الليرات الجديدة لكل دولار (§4)، أو null ما دام المسؤول لم يضبطه. */
export interface Family {
  id: number;
  name: string;
  monthly_income: number;
  base_currency: Currency;
  usd_rate: number | null;
}

/** جواب الدخول والتسجيل والانضمام: رمز الدخول والعضو صاحبه. */
export interface LoginReply {
  access_token: string;
  token_type: string;
  member: Member;
}

/** GET /me: العضو الداخل وعائلته. */
export interface Profile {
  member: Member;
  family: Family;
}

/** استدعاء أداة واحد في دور، كما يعيده `/chat` في `steps`. */
export interface Step {
  step: number;
  tool: string;
  arguments: unknown;
  status: string;
  latency_ms: number;
}

/** تنبيه ميزانية بعد مصروف: `warning` من 80 % من الحد، و`over` من 100 %. */
export interface BudgetAlert {
  category: string;
  status: "warning" | "over";
  spent: number;
  limit: number;
  percent_used: number | null;
}

export type ActionStatus = "pending" | "confirmed" | "cancelled" | "expired";

/**
 * تعديل أو حذف ينتظر تأكيد العضو (§6.5). يأتي `status` مع الرسائل السابقة (GET /messages): البطاقة التي لم تعد
 * عمليتها معلّقة تظهر معطَّلة ومعها نتيجتها.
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

/** POST /chat: الرد، وخطوات الأدوات، وتنبيهات الميزانية، ورقم الرسالة المحفوظة، وبطاقة عند الحاجة إلى تأكيد. */
export interface ChatReply {
  reply: string;
  steps: Step[];
  alerts: BudgetAlert[];
  message_id: number;
  pending_action?: PendingAction;
}

/** رسالة من GET /messages. يحمل الرد أيضاً ما أعاده /chat معه: الخطوات والتنبيهات وبطاقته. */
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
 * ما يعيده زر التأكيد أو الإلغاء. يكتب الخادم الجواب في المحادثة أيضاً: رسالة العضو (عنوان الزر، ورقمها `message_id`)
 * ثم `reply`، تماماً كما لو كُتبت «اي» أو «لا» في المحادثة.
 */
export interface ActionResult {
  id: number;
  status: "confirmed" | "cancelled";
  action: PendingAction["action"];
  reply: string;
  message_id: number;
}

/**
 * هدف ادخار مع تقدمه، ويحسبه الخادم عند كل قراءة (§7.2). المبالغ بالعملة الأساسية للعائلة، وتكون `required_per_month`
 * null بعد مرور الموعد النهائي.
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

/** هدف جديد (للمسؤولين فقط). `deadline` بصيغة YYYY-MM-DD، أو YYYY-MM لآخر يوم من ذلك الشهر. */
export interface NewGoal {
  name: string;
  target_amount: number;
  deadline: string;
  currency?: Currency;
}

/** فئة في شهر مقابل حدها الساري (check_budget). تكون `percent_used` null إذا كان الحد 0. */
export interface BudgetRow {
  category: string;
  spent: number;
  limit: number;
  limit_source: BudgetSource;
  remaining: number;
  percent_used: number | null;
  status: "ok" | "warning" | "over";
}

/** فئة إنفاقها أعلى بوضوح من المعتاد (§7.2): من أول الشهر إلى اليوم مقابل متوسط الأشهر السابقة. */
export interface TrendAlert {
  category: string;
  spent: number;
  average: number;
  change_percent: number;
}

/** GET /summary: تقرير الشهر، وتنبيهات ميزانيته، والأهداف النشطة، وتنبيهات الاتجاه (§8). */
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

/** مصروف كما يعيده GET /expenses: المبلغ والعملة الأصليان، والمبلغ بالعملة الأساسية. */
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
 * المرشحات التي يفهمها GET /expenses: `period` كلمة مفتاحية (this_month …) أو YYYY-MM؛ و`start` و`end` مدى؛ و`member`
 * رقم أو اسم مستخدم أو اسم أو "me"، ولا يحق للعضو أن يسمّي إلا نفسه.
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

/** صفحة واحدة من المصاريف، مع الفترة التي انتهت إليها المرشحات (null بلا فترة). */
export interface ExpenseList {
  period: { start: string; end: string } | null;
  expenses: Expense[];
  limit: number;
  offset: number;
}

/** PATCH /expenses/{id}: الحقول المطلوب تغييرها فقط. */
export interface ExpenseChanges {
  amount?: number;
  category?: string;
  currency?: Currency;
  date?: string;
  description?: string;
}

/** من أين يأتي الحد: هذا الشهر فقط، أو كل شهر، أو الدخل × نسبة الفئة. */
export type BudgetSource = "month" | "recurring" | "income_percent";

/** GET /budgets: الحد الساري لكل فئة في `month`، ومن أين أتى. */
export interface BudgetsReply {
  month: string;
  currency: Currency;
  budgets: { category: string; limit: number; source: BudgetSource }[];
}

/** PUT /budgets: من دون `month` يسري الحد على كل شهر. */
export interface BudgetInput {
  category: string;
  amount: number;
  month?: string;
  currency?: Currency;
}

/** رمز دعوة (للمسؤولين فقط)، صالح حتى `expires_at`. */
export interface Invite {
  id: number;
  code: string;
  role: Role;
  created_by: number;
  expires_at: string;
}

/** PUT /family: الإعدادات المطلوب تغييرها فقط (للمسؤولين فقط). */
export interface FamilyChanges {
  name?: string;
  monthly_income?: number;
  base_currency?: Currency;
  usd_rate?: number;
}

/** POST /auth/register-family: العائلة الجديدة وعضوها الأول، وهو المسؤول. */
export interface RegisterFamilyInput {
  family_name: string;
  monthly_income: number;
  base_currency: Currency;
  name: string;
  username: string;
  password: string;
}

/** POST /auth/join: رمز دعوة وحساب العضو الجديد. */
export interface JoinInput {
  code: string;
  name: string;
  username: string;
  password: string;
}

/** النصوص العربية للأخطاء التي لا تأتي من الخادم برسالة خاصة بها. */
export const MESSAGES = {
  network: "تعذّر الاتصال بالخادم.",
  sessionOver: "انتهت جلستك، سجّل الدخول من جديد.",
  badLogin: "اسم المستخدم أو كلمة المرور غير صحيحة.",
  forbidden: "هذه المعلومة متاحة لمسؤول العائلة فقط.",
  locked: "تم قفل الدخول مؤقتاً.",
  unavailable: "المساعد متوقف حالياً.",
  unexpected: "حدث خطأ غير متوقع، حاول مرة أخرى.",
};

/** الأسماء العربية لحقول الطلب، لخطأ 422 ليست رسالة الخادم فيه عربية. */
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
 * فشل من الـ API: حالة HTTP في `status` (0 إذا تعذر الوصول إلى الخادم)، ورمز الخطأ `code`، والحقول المسببة `fields`،
 * و`message` وهو النص العربي الذي يراه المستخدم.
 */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly fields: string[];
  /** نص الخادم نفسه، منفصلاً عن رسالة المستخدم: تقرؤه بطاقة التأكيد (409). */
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

/** النص العربي لخطأ حسب حالته: نص الخادم إذا كان عربياً، وإلا رسالة ثابتة (وتسمّي رسالة 422 الحقول المسببة). */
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

/** يضبطها التطبيق مرة واحدة، للعودة إلى صفحة الدخول عند انتهاء الجلسة. */
export function setUnauthorizedHandler(handler: () => void): void {
  onUnauthorized = handler;
}

interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
}

/**
 * ترسل طلباً واحداً مع رمز الدخول وجسم JSON، وتعيد JSON المقروء. عند الفشل ترمي ApiError: الحالة 0 لفشل الشبكة، وإلا
 * حالة الخادم وخطؤه. وخطأ 401 على طلب معه رمز يمسح الرمز أيضاً ويستدعي معالج انتهاء الجلسة.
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

/** تنشئ عائلة ومسؤولها، وتعيد رمز الدخول. ترمي ApiError عند الفشل، مثل كل الدوال هنا. */
export function registerFamily(input: RegisterFamilyInput): Promise<LoginReply> {
  return request("/auth/register-family", { method: "POST", body: input });
}

/** تنضم إلى عائلة برمز دعوة، وتعيد رمز الدخول. ترمي ApiError عند الفشل، مثل كل الدوال هنا. */
export function joinFamily(input: JoinInput): Promise<LoginReply> {
  return request("/auth/join", { method: "POST", body: input });
}

/** تسجّل الدخول وتعيد رمز الدخول (كلمة السر الخاطئة 401 مع badLogin). ترمي ApiError عند الفشل، مثل كل الدوال هنا. */
export function login(username: string, password: string): Promise<LoginReply> {
  return request("/auth/login", { method: "POST", body: { username, password } });
}

/** العضو الداخل وعائلته. ترمي ApiError عند الفشل، مثل كل الدوال هنا. */
export function getMe(): Promise<Profile> {
  return request("/me");
}

/** ترسل رسالة محادثة واحدة إلى الوكيل وتعيد رده. ترمي ApiError عند الفشل، مثل كل الدوال هنا. */
export function sendMessage(message: string): Promise<ChatReply> {
  return request("/chat", { method: "POST", body: { message } });
}

/** أحدث `limit` رسالة من محادثة العضو، من الأقدم إلى الأحدث. ترمي ApiError عند الفشل، مثل كل الدوال هنا. */
export async function getMessages(limit = 50): Promise<StoredMessage[]> {
  const data = await request<{ messages: StoredMessage[] }>(`/messages?limit=${limit}`);
  return data.messages;
}

/** تؤكد تعديلاً أو حذفاً معلّقاً (409 إذا لم يعد معلّقاً). ترمي ApiError عند الفشل، مثل كل الدوال هنا. */
export function confirmAction(id: number): Promise<ActionResult> {
  return request(`/actions/${id}/confirm`, { method: "POST" });
}

/** تلغي تعديلاً أو حذفاً معلّقاً (409 إذا لم يعد معلّقاً). ترمي ApiError عند الفشل، مثل كل الدوال هنا. */
export function cancelAction(id: number): Promise<ActionResult> {
  return request(`/actions/${id}/cancel`, { method: "POST" });
}

/** النص `?a=1&b=2` من القيم المضبوطة، وفارغ إذا لم تُضبط أي قيمة. */
function query(values: Record<string, string | number | undefined>): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(values)) {
    if (value !== undefined && value !== "") params.set(key, String(value));
  }
  const text = params.toString();
  return text ? `?${text}` : "";
}

/** لوحة معلومات `month` (بصيغة YYYY-MM، وهذا الشهر إن لم يُذكر). ترمي ApiError عند الفشل، مثل كل الدوال هنا. */
export function getSummary(month?: string): Promise<Summary> {
  return request(`/summary${query({ month })}`);
}

/** المصاريف المطابقة لـ `filters`، الأحدث أولاً. ترمي ApiError عند الفشل، مثل كل الدوال هنا. */
export function getExpenses(filters: ExpenseFilters = {}): Promise<ExpenseList> {
  return request(`/expenses${query({ ...filters })}`);
}

/** تغيّر مصروفاً مباشرة (نموذج الصفحة، بلا بطاقة تأكيد). ترمي ApiError عند الفشل، مثل كل الدوال هنا. */
export function updateExpense(id: number, changes: ExpenseChanges): Promise<Expense> {
  return request(`/expenses/${id}`, { method: "PATCH", body: changes });
}

/** تحذف مصروفاً مباشرة وتعيد ما كان عليه. ترمي ApiError عند الفشل، مثل كل الدوال هنا. */
export function deleteExpense(id: number): Promise<Expense> {
  return request(`/expenses/${id}`, { method: "DELETE" });
}

/** الحدود السارية في `month` (هذا الشهر إن لم يُذكر). ترمي ApiError عند الفشل، مثل كل الدوال هنا. */
export function getBudgets(month?: string): Promise<BudgetsReply> {
  return request(`/budgets${query({ month })}`);
}

/** تضع حد فئة، لشهر واحد أو لكل شهر (للمسؤولين فقط). ترمي ApiError عند الفشل، مثل كل الدوال هنا. */
export function setBudget(input: BudgetInput): Promise<{ category: string; month: string | null; monthly_limit: number; currency: Currency }> {
  return request("/budgets", { method: "PUT", body: input });
}

/** كل أعضاء العائلة (للمسؤولين فقط). ترمي ApiError عند الفشل، مثل كل الدوال هنا. */
export async function getMembers(): Promise<Member[]> {
  const data = await request<{ members: Member[] }>("/members");
  return data.members;
}

/** تجعل العضو مسؤولاً أو عضواً عادياً (للمسؤولين فقط). ترمي ApiError عند الفشل، مثل كل الدوال هنا. */
export function changeRole(id: number, role: Role): Promise<Member> {
  return request(`/members/${id}/role`, { method: "PUT", body: { role } });
}

/** توقف العضو: لا يُحذف شيء، وتبقى مصاريفه في كل مجموع (§5). ترمي ApiError عند الفشل، مثل كل الدوال هنا. */
export function removeMember(id: number): Promise<Member> {
  return request(`/members/${id}`, { method: "DELETE" });
}

/** رمز دعوة جديد للدور `role` (للمسؤولين فقط). ترمي ApiError عند الفشل، مثل كل الدوال هنا. */
export function createInvite(role: Role): Promise<Invite> {
  return request("/invites", { method: "POST", body: { role } });
}

/** دعوات العائلة المفتوحة (للمسؤولين فقط). ترمي ApiError عند الفشل، مثل كل الدوال هنا. */
export async function getInvites(): Promise<Invite[]> {
  const data = await request<{ invites: Invite[] }>("/invites");
  return data.invites;
}

/** تلغي دعوة قبل استعمالها (للمسؤولين فقط). ترمي ApiError عند الفشل، مثل كل الدوال هنا. */
export function revokeInvite(id: number): Promise<{ id: number; revoked: boolean }> {
  return request(`/invites/${id}`, { method: "DELETE" });
}

/** تغيّر إعدادات العائلة (للمسؤولين فقط). ترمي ApiError عند الفشل، مثل كل الدوال هنا. */
export function updateFamily(changes: FamilyChanges): Promise<Family> {
  return request("/family", { method: "PUT", body: changes });
}

/** كل أهداف العائلة، والنشطة أولاً. ترمي ApiError عند الفشل، مثل كل الدوال هنا. */
export async function getGoals(): Promise<Goal[]> {
  const data = await request<{ goals: Goal[] }>("/goals");
  return data.goals;
}

/** تنشئ هدف ادخار (للمسؤولين فقط). ترمي ApiError عند الفشل، مثل كل الدوال هنا. */
export function createGoal(goal: NewGoal): Promise<Goal> {
  return request("/goals", { method: "POST", body: goal });
}

/** تلغي الهدف: لا يُحذف شيء، وتبقى مدخراته مسجَّلة. ترمي ApiError عند الفشل، مثل كل الدوال هنا. */
export function cancelGoal(id: number): Promise<Goal> {
  return request(`/goals/${id}`, { method: "DELETE" });
}
