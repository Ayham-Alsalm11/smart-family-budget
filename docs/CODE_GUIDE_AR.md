# دليل الكود: وكيل ميزانية العائلة (مشروع التخرج 2)

النسخة الإنكليزية من هذا الدليل: [CODE_GUIDE.md](CODE_GUIDE.md).

دليل لقراءة الكود: أين كل ملف، وماذا يحدث للرسالة، وأين تعيش كل قاعدة. كل ما هنا مأخوذ من الكود على الفرع
`gp2-agent`. والمواصفات التي ينفذها الكود في [ARCHITECTURE.md](ARCHITECTURE.md)، وأرقام § أدناه تشير إليها.

كلمات تتكرر هنا: الوكيل (agent)، والأداة (tool)، والمخطط (schema)، والتضمين (embedding) أي تحويل النص إلى متجه أرقام،
والعملية المعلّقة (pending action) أي تعديل أو حذف ينتظر التأكيد. الـ prompt هو النص الذي نرسله إلى النموذج.

---

## 1. خريطة المجلدات والملفات

### الخادم (backend): `backend/app/`

| الملف | ما هو |
|---|---|
| `main.py` | `create_app`: تطبيق FastAPI ومساراته و`/health` والإقلاع (الجداول، والفئات، وتحمية Ollama، وعميل Groq واحد) |
| `settings.py` | `Settings`: كل الإعدادات من متغيرات البيئة ومن `backend/.env`؛ و`get_settings` |
| `cli.py` | محادثة من الطرفية للتطوير (`python -m app.cli`) |
| `textnorm.py` | `normalise`: تطبيع النص العربي لقواعد نعم/لا ولكلمات الفئات المفتاحية |
| `agent/loop.py` | `run_turn`: حلقة ReAct لرسالة مستخدم واحدة (§6.1 و§6.2) |
| `agent/prompts.py` | `build_system_prompt`: الـ system prompt، وتلميحات الفئات، وقسم التصحيحات (§6.4) |
| `agent/confirm.py` | التأكيد من المحادثة أو من الزر: `classify` و`answer_pending` و`answer_action` و`record_answer` و`preview_text` (§6.5) |
| `agent/grounding.py` | `correct_years` و`ungrounded_numbers`: الأرقام التي في الرد ولا تسندها أي نتيجة أداة (§6.9) |
| `agent/memory.py` | ذاكرة المحادثة (§6.8): `recent_messages` و`memory_for_model` و`known_expense_ids` و`linked_source_text` |
| `agent/context.py` | `ToolContext`: العائلة والعضو والدور وتاريخ اليوم والنموذج في الطلب الواحد |
| `api/auth.py` | `POST /auth/register-family` و`/auth/join` و`/auth/login`، و`GET /me` |
| `api/chat.py` | `POST /chat` (دور واحد للوكيل) و`GET /messages` |
| `api/actions.py` | `POST /actions/{id}/confirm` و`/cancel`: زرّا التأكيد والإلغاء |
| `api/expenses.py` | `GET /expenses`، و`PATCH` و`DELETE /expenses/{id}` |
| `api/summary.py` | `GET /summary`: لوحة المعلومات |
| `api/budgets.py` | `GET` و`PUT /budgets` |
| `api/family.py` | الأعضاء والدعوات وإعدادات العائلة (للمسؤولين) |
| `api/goals.py` | `GET` و`POST` و`DELETE /goals` |
| `api/deps.py` | `ResourceId`، و`get_rag`: المضمّن (embedder) ومخزن المتجهات عندما تعمل الخدمتان |
| `api/errors.py` | شكل JSON واحد لأخطاء الـ API كله، وتحويل أخطاء الخدمات إلى رموز HTTP |
| `auth/tokens.py` | JWT: `create_token` و`read_token` و`require_secret` |
| `auth/passwords.py` | قواعد كلمات السر وbcrypt: `validate_password` و`hash_password` و`verify_password` |
| `auth/dependencies.py` | اعتماديات FastAPI: `get_session` و`current_member` و`tool_context` |
| `db/models.py` | جداول SQLAlchemy (§4): `Family` و`Member` و`Invite` و`Category` و`SavingsGoal` و`Expense` و`Budget` و`Message` و`PendingAction` و`Correction` و`ToolLog` و`LlmCall` |
| `db/session.py` | `make_engine` (SQLite مع المفاتيح الأجنبية) و`make_session_factory` و`init_db` |
| `db/categories.py` | الفئات الـ 12 من مشروع التخرج 1، و`categories_in_text` للبحث |
| `db/seed.py` | `seed_categories` والعائلة التجريبية (`python -m app.db.seed`) |
| `llm/client.py` | `GroqClient.chat`: إعادة المحاولة، ومحدِّد المعدل (rate limiter)، وأخطاء لها أنواع (§6.3) |
| `rag/embeddings.py` | `OllamaEmbedder`: تضمينات BGE-M3 عبر Ollama |
| `rag/vector_store.py` | `ChromaVectorStore`: المجموعتان `expenses` و`corrections`؛ و`scope_filter` |
| `rag/reindex.py` | `python -m app.rag.reindex`: يضمّن المصاريف الناقصة من ChromaDB |
| `services/expenses.py` | إضافة مصروف وقراءته وسرده وتعديله وحذفه بقواعد §5، وفهرسة المتجهات |
| `services/pending.py` | التعديلات والحذف المعلّق: `request_change` و`execute_action` و`cancel_action` |
| `services/reports.py` | `get_total` و`get_breakdown` و`compare_months` و`monthly_report` |
| `services/budgets.py` | الحد الساري (§4)، و`set_budget` و`check_budget` و`budget_alerts` |
| `services/goals.py` | أهداف الادخار: `create_goal` و`check_goals` و`progress` و`goal_for_expense` و`cancel_goal` |
| `services/insights.py` | `get_insights` و`trend_alerts` للمساعد المالي (§7.2) |
| `services/currency.py` | `to_base` و`convert` و`convert_for_family`، وقراءة المبالغ والأسعار |
| `services/corrections.py` | ذاكرة التصحيحات (§6.7): `record_edit` و`record_correction` و`similar_corrections` |
| `services/periods.py` | `resolve_period`: من كلمة الفترة إلى مجال تواريخ (§7.4) |
| `services/accounts.py` | التسجيل، والدعوات، والدخول مع قفل الحساب، والأعضاء، وإعدادات العائلة (§5) |
| `services/conversation.py` | `recent_conversation`: `GET /messages` مع خطوات كل رد وبطاقته |
| `services/errors.py` | `ServiceError` وأنواعه الفرعية؛ والحقل `code` فيها هو رمز الخطأ في الأدوات وفي الـ API |
| `tools/schemas.py` | `TOOL_SCHEMAS`: مخططات JSON الـ 15 المرسلة إلى النموذج |
| `tools/arguments.py` | نموذج Pydantic لوسائط كل أداة |
| `tools/dispatch.py` | `dispatch`: يتحقق من استدعاء الأداة، ويستدعي الخدمة، ويغلّف النتيجة (§7) |

### في الأماكن الأخرى

| المسار | ما هو |
|---|---|
| `backend/scripts/` | تشغيلات تطوير على Groq الحقيقي: `smoke_groq` و`measure_tokens` و`api_smoke` و`run_scenarios`؛ و`seed_demo`، أي العائلة التجريبية للعرض (بلا Groq) |
| `backend/tests/` | اختبارات pytest للخادم (القسم 6) |
| `eval/` | سكربتات تقييم RQ1 وRQ2 وRQ3 (القسم 5)، و`eval/tests/` |
| `data/eval/` | بيانات التقييم المجمَّدة و`manifest.json` (§9.1) |
| `results/` | مجلد لكل تشغيل تقييم |
| `web/src/App.tsx` | مسارات واجهة الويب |
| `web/src/api/client.ts` | الملف الوحيد الذي يستدعي الخادم: دالة لكل مسار، والأخطاء نص عربي |
| `web/src/auth/` | `session.ts` (رمز الدخول في localStorage)، و`rules.ts` (قواعد الحسابات في §5)، و`RequireAuth.tsx` |
| `web/src/pages/` | `ChatPage` و`DashboardPage` و`ExpensesPage` و`BudgetsPage` و`GoalsPage` و`FamilyPage` و`LoginPage` و`RegisterPage` و`JoinPage` |
| `web/src/components/` | `ConfirmationCard` و`AgentSteps` و`AlertBar` و`MarkdownText` و`AppLayout`، وأجزاء النماذج، و`format.ts` و`categories.ts` |
| `web/src/test/` | إعداد Vitest وfetch وهمي (`http.ts`): بلا خادم وبلا Groq |
| `baseline/` | مشروع التخرج 1 بلا تغيير (خط الأساس في RQ2) |
| `docker-compose.yml` و`backend/Dockerfile` و`web/Dockerfile` | النشر (§1.1) |
| `start.ps1` و`stop.ps1` | تشغيل النظام كله وإيقافه على Windows بأمر واحد، بلا Docker |
| `.github/workflows/ci.yml` | الفحص الآلي (CI): اختبارات الخادم، واختبارات الويب وبناؤه، وبناء Docker و`/health` |

---

## 2. رحلة رسالتين

### 2.1 «دفعت 5000 بنزين»

1. **الويب.** تستدعي `ChatPage` الدالة `sendMessage` في `web/src/api/client.ts`، فترسل `{"message": …}` إلى `/chat`
   مع رمز الدخول.
2. **الـ API.** الدالة `chat` في `backend/app/api/chat.py`. اعتمادياتها:
   - `current_member` و`tool_context` (`auth/dependencies.py`): تقرآن العضو من JWT ومن قاعدة البيانات، وتبنيان
     `ToolContext`؛
   - `get_rag` (`api/deps.py`): تعطي المضمّن ومخزن المتجهات عندما يعمل Ollama وChromaDB.

   ثم تستدعي `chat` الدالة `run_turn` مع عميل `GroqClient` الوحيد في التطبيق ومع `TurnOptions.from_settings`.
3. **قبل النموذج** (`run_turn` في `agent/loop.py`):
   - تقرأ `recent_messages` رسائل العضو السابقة.
   - تعيد `waiting_for_an_answer` (`agent/confirm.py`) القيمة false، لأن الرد الأخير لم يطلب تأكيداً.
   - تُخزَّن رسالة المستخدم سطراً في جدول `Message`.
   - تحوّل `memory_for_model` السجل إلى رسائل محادثة تحت سقف الرموز (tokens).
   - يُبنى `ToolDeps`، وفيه `source_text` (من `linked_source_text`) وأرقام المصاريف المسموحة (من
     `known_expense_ids`).
   - إذا كانت ذاكرة التصحيحات تعمل، تسترجع `similar_corrections` (`services/corrections.py`) حتى 3 تصحيحات سابقة تحت
     `CORRECTIONS_MAX_DISTANCE`.
   - تكتب `build_system_prompt` (`agent/prompts.py`) الـ system prompt.
4. **الخطوة 1، النموذج.** تنتظر `GroqClient.chat` (`llm/client.py`) دورها عند `RateLimiter` الخاص بالنموذج، ثم ترسل
   الرسائل و`TOOL_SCHEMAS`. وتُكتب كل محاولة في `llm_calls` عبر الدالة `record` الممرَّرة إليها. يعيد النموذج استدعاء
   أداة أصلياً (native tool call): `add_expense {"amount": 5000, "category": "بنزين ومواصلات"}`.
5. **الأداة.** تتحقق `dispatch` (`tools/dispatch.py`) من الوسائط حسب `AddExpense` (`tools/arguments.py`)، ثم تشغّل
   `_add_expense`:
   - لا تعطي `goals.goal_for_expense` هدفاً (الفئة ليست «ادخار»).
   - `expenses.add_expense` (`services/expenses.py`):
     - تأخذ العملة الأساسية للعائلة وتاريخ اليوم، لأن الرسالة لم تذكرهما؛
     - تحوّل المبلغ بـ `to_base` (`services/currency.py`)؛
     - تخزّن `Expense` باسم السائل، مع `created_by_agent=True` والرسالة في `source_text`؛
     - تضمّنه في المجموعة `expenses` بـ `index_expense`. إذا فشل التضمين يبقى `embedded_at` فارغاً، ولا يُلغى المصروف.
   - تعيد `budgets.check_budget` و`budget_alerts` تنبيه الفئة إن وُجد.

   تذهب نتيجة JSON إلى `tool_log` وتعود إلى النموذج.
6. **الخطوة 2، الرد.** يجيب النموذج نصاً. لا تجد `correct_years` و`ungrounded_numbers` (`agent/grounding.py`) ما
   يُصلَح، لأن 5000 موجودة في نتيجة الأداة. يُخزَّن الرد رسالة مساعد في `Message` مع ملخص أدواته (`_summary`، مثل
   `add_expense → #123`)، فتجد «امسحه» لاحقاً رقم المصروف.
7. **العودة إلى الويب.** تعيد `chat` الحقول `reply` و`steps` و`alerts` و`message_id`. تعرض `ChatPage` الرد
   (`MarkdownText`) وخطوات الأدوات (`AgentSteps`) وأي تنبيه ميزانية (`AlertBar`).

### 2.2 «امسح مصروف البنزين»، ثم «اي»

**الرسالة الأولى.**
1. يصل المسار نفسه إلى `run_turn` والنموذج. حسب قاعدة الـ prompt («find its id with list_expenses or search_expenses,
   take the newest match»، أي ابحث عن رقمه بإحدى الأداتين وخذ الأحدث)، يستدعي النموذج `list_expenses` مع الفئة، أو
   `search_expenses`.
2. تضيف `_expense_ids` (`agent/loop.py`) الأرقام التي في تلك النتيجة إلى `deps.known_expense_ids`.
3. يستدعي النموذج `delete_expense {"expense_id": …}`. داخل `dispatch`:
   - ترفض `_require_known_id` أي رقم لم يظهر في المحادثة. هذا يمنع رقماً مخمَّناً من إصابة مصروف لا علاقة له.
   - `pending.request_change` (`services/pending.py`):
     - تفحص الملكية عبر `get_expense`؛
     - تلغي أي عملية معلّقة أقدم للعضو؛
     - تخزّن `PendingAction` تنتهي بعد 10 دقائق (`CONFIRMATION_MINUTES`).
   - ترمي `_delete_expense` الخطأ `ToolFailure("confirmation_required", …)` ومعه المعاينة و`confirmation_id`.
4. ترى `run_turn` الحالة `confirmation_required` فتنهي الدور **بلا استدعاء آخر للنموذج**:
   - يُملأ `pending_action`؛
   - الرد هو `preview_text` (`agent/confirm.py`)، ويكتبه الخادم؛
   - تُخزَّن رسالة المساعد مع `ended_by = "confirmation"`.
5. يعرض الويب بطاقة `ConfirmationCard` بزرّي التأكيد والإلغاء.

**الرسالة الثانية، «اي».**
1. يصل `POST /chat` إلى `run_turn` مرة أخرى.
2. تعيد `waiting_for_an_answer` الآن true، فتعمل `answer_pending`:
   - تعيد `classify("اي")` القيمة `"yes"`. تتحقق من أن الرسالة 4 كلمات أو أقل، وفيها كلمة موافقة، وليس فيها كلمة رفض
     ولا رقم ولا نفي.
   - تُحمَّل أحدث عملية معلّقة للعضو.
3. تستدعي `answer_action` الدالة `pending.execute_action`:
   - تتأكد `_open_action` أن العملية للسائل نفسه، وما زالت معلّقة، ولم تنتهِ مهلتها.
   - تعلّمها `_claim` مؤكَّدة بأمر UPDATE واحد مشروط، فلا يمكن أن يُنفَّذ تأكيدان معاً.
   - تحذف `expenses.delete_expense` السطر، ثم المتجه.
4. `_finish_without_model` ← `record_answer`: تُكتب «اي» رسالةً من العضو، ورد الخادم («تم ✅ حذفت: …»، مع
   `ended_by = "confirmed"`)، وسطر `confirm_action` في `tool_log` عند الخطوة 0. **لا يُستدعى النموذج اللغوي أبداً.**
5. والضغط على زر البطاقة بدلاً من ذلك يفعل الشيء نفسه:
   - `confirmAction` ← `POST /actions/{id}/confirm` (`api/actions.py`) ← `answer_action` و`record_answer`؛
   - يُكتب نص الزر «تأكيد» رسالةً من العضو.

---

## 3. الأدوات الـ 15

كل الدوال المنفِّذة (handlers) في `backend/app/tools/dispatch.py` ومسجَّلة في `TOOLS`، ومخططاتها في
`tools/schemas.py`. «العضو» هنا فرد من العائلة ليس مسؤولاً.

| # | الأداة | الدالة المنفِّذة | دوال الخدمات | تحتاج إلى تأكيد؟ | من يستعملها |
|---|---|---|---|---|---|
| 1 | `add_expense` | `_add_expense` | `goals.goal_for_expense`، `expenses.add_expense`، `budgets.check_budget` | لا | الجميع؛ ويُسجَّل المصروف دائماً باسم السائل |
| 2 | `edit_expense` | `_edit_expense` | `pending.request_change` ← لاحقاً `expenses.update_expense` | **نعم** | المسؤول: أي مصروف في العائلة؛ العضو: مصاريفه فقط |
| 3 | `delete_expense` | `_delete_expense` | `pending.request_change` ← لاحقاً `expenses.delete_expense` | **نعم** | المسؤول: أي مصروف؛ العضو: مصاريفه فقط |
| 4 | `list_expenses` | `_list_expenses` | `expenses.list_expenses` | لا | المسؤول: الكل؛ العضو: مصاريفه فقط |
| 5 | `get_total` | `_get_total` | `reports.get_total` | لا | الجميع (مجموع العائلة)؛ والتصفية على عضو للمسؤولين فقط أو على "me" |
| 6 | `get_breakdown` | `_get_breakdown` | `reports.get_breakdown` | لا | الجميع حسب الفئة؛ وحسب العضو للمسؤولين فقط |
| 7 | `compare_months` | `_compare_months` | `reports.compare_months` | لا | الجميع (على مستوى العائلة) |
| 8 | `search_expenses` | `_search_expenses` | `ChromaVectorStore.query`، `expenses.get_expense`، `expenses.list_expenses` | لا | المسؤول: الكل؛ العضو: مصاريفه فقط |
| 9 | `check_budget` | `_check_budget` | `budgets.check_budget` | لا | الجميع (على مستوى العائلة) |
| 10 | `set_budget` | `_set_budget` | `budgets.set_budget` | لا | **المسؤولون فقط** (وهي أيضاً في `MANAGER_TOOLS`) |
| 11 | `set_savings_goal` | `_set_savings_goal` | `goals.create_goal` | لا | **المسؤولون فقط** (وهي أيضاً في `MANAGER_TOOLS`) |
| 12 | `check_savings_goal` | `_check_savings_goal` | `goals.check_goals` | لا | الجميع |
| 13 | `get_insights` | `_get_insights` | `insights.get_insights` | لا | الجميع (على مستوى العائلة) |
| 14 | `ask_clarification` | `_ask_clarification` | لا شيء (تعيد السؤال وتنهي الدور) | لا | الجميع |
| 15 | `convert_currency` | `_convert_currency` | `currency.convert_for_family` | لا | الجميع (قراءة فقط، بأسعار العائلة) |

---

## 4. كيف تعمل الآليات الأساسية

### التأكيد (§6.5)

- لا يستطيع النموذج أن ينفذ تعديلاً ولا حذفاً. لا يوجد `confirmation_id` في المخططات، والأداتان `edit_expense`
  و`delete_expense` تنشئان `PendingAction` فقط (`services/pending.py:request_change`).
- تنهي `run_turn` الدور فور أن تجيب أداة بـ `confirmation_required`. نص المعاينة من الخادم
  (`agent/confirm.py:preview_text`).
- ينفذ العمليةَ إنسانٌ بإحدى طريقتين، وكلتاهما تمر من `answer_action` ← `execute_action`:
  - زر (`api/actions.py`)؛
  - نعم أو لا قصيرة في المحادثة (`answer_pending` مع `classify`).
- تعيد `execute_action` فحص الملكية والحالة والمهلة. وتستعمل `_claim` أمر UPDATE واحداً مشروطاً ضد التنفيذ المزدوج.
- للعضو عملية معلّقة واحدة على الأكثر. وأي رسالة أخرى في الوسط تقطع الصلة، لأن `waiting_for_an_answer` لا تنظر إلا إلى
  آخر رسالة من المساعد.

### فحص سند الأرقام (Grounding، §6.9)

- يطبّع `agent/grounding.py` أرقام الرد: الأرقام العربية، والفواصل، وكلمتي «ألف» و«مليون».
- تجمع `collect_evidence` ما يسندها:
  - أرقام نتائج الأدوات؛
  - النسب داخل كل كائن في النتيجة؛
  - سنوات التواريخ؛
  - رسالة المستخدم نفسها.
- تعلّم `ungrounded_numbers` كل رقم في الرد بلا سند. يُقبل الرقم المقرَّب ضمن نصف دقته المعروضة، وتُقبل النسبة المئوية
  ضمن ±0.1.
- قبل ذلك تصلح `correct_years` التاريخ الذي يظهر شهره ويومه في النتائج مع سنة أخرى.
- في `run_turn` يحصل الرد المعلَّم على طلب إصلاح **واحد** (`REPAIR_REQUEST`، والإعداد `GROUNDING_REPAIR`). إذا فشل
  استدعاء الإصلاح نفسه (خطأ، أو حد الخطوات، أو رد فارغ) يبقى الرد الأول.
- وما بقي بلا سند يُسجَّل سطراً باسم `grounding` في `tool_log`.

### الصلاحيات (§5)

- تأتي العائلة والعضو والدور من رمز الدخول ومن قاعدة البيانات فقط. تبني `auth/dependencies.py:tool_context` كائن
  `ToolContext`، ولا يستطيع النموذج أن يختارها.
- تعيش القواعد في `services/`، فلا يمكن أن تختلف الأدوات عن الـ REST API:
  - لا تسمح `_load_expense` في `services/expenses.py` للعضو إلا بمصاريفه؛
  - ترفض `resolve_member_filter` أسماء الأعضاء الآخرين إذا كان السائل عضواً؛
  - تستدعي `set_budget` و`create_goal` و`cancel_goal` ودوال `accounts` الخاصية `is_manager`.
- سجل عائلة أخرى جوابه `NotFoundError` (404)، فلا يُكشف أنه موجود.
- ترفض `dispatch` أدوات `MANAGER_TOOLS` للعضو قبل التحقق من الوسائط. وإلا لسأل النموذجُ العضوَ عن وسيط لعملية لا
  يستطيع القيام بها.
- استعلامات المتجهات مقيَّدة بـ `rag/vector_store.py:scope_filter`. وتُفحص التصحيحات مرة أخرى في SQL
  (`similar_corrections`).
- تُجزَّأ (hash) كلمات السر بـ bcrypt (`auth/passwords.py`). ويستعمل الدخول عدّاداً يقفل الحساب
  (`services/accounts.py:login`).
- رموز الدخول JWT بخوارزمية HS256 (`auth/tokens.py`). وترفض `require_secret` أي `JWT_SECRET` أقصر من 32 محرفاً.

### ذاكرة المحادثة (§6.8)

- تقرأ `agent/memory.py:recent_messages` رسائل العضو نفسه: آخر `MEMORY_MESSAGES` (10) خلال `MEMORY_HOURS` (24).
- تُسقط `memory_for_model` الأقدم عند تجاوز `MEMORY_MAX_TOKENS` (600).
- تقص `_to_chat` الرد الطويل إلى 300 محرف، وتضيف ملخص أدواته بين قوسين. بهذا تصل «امسح التاني» إلى رقم مصروف.
- تبني `known_expense_ids` مجموعة الأرقام التي يجوز أن يستعملها التعديل أو الحذف. تحسب الأرقام التي في الملخصات المرسلة
  فعلاً، والأرقام التي حددها المستخدم («#65»، «رقم 65»).
- بعد سؤال توضيح تخزّن `linked_source_text` في `source_text` للمصروف النص «<الرسالة الأصلية> ← <الجواب>».

### ذاكرة التصحيحات (§6.7) والعتبة 0.54

- **التسجيل.** تستدعي `services/expenses.py:update_expense` الدالة `services/corrections.py:record_edit` بعد كل تعديل
  محفوظ. وهذا يشمل التعديل المؤكَّد في المحادثة، وزر التأكيد، و`PATCH`.
  - لا يُسجَّل تصحيح إلا لمصروف أنشأه الوكيل وله `source_text`، وعندما يتغير حقل حاسم (الفئة أو المبلغ أو العملة أو
    التاريخ).
  - تكتب `record_correction` سطراً في `corrections` ومتجهه في المجموعة `corrections`.
- **الاسترجاع.** تضمّن `similar_corrections` الرسالة الجديدة وتأخذ الأقرب 3 (`CORRECTIONS_K`) ضمن نطاق السائل، وتبقي ما
  كانت مسافته `CORRECTIONS_MAX_DISTANCE` أو أقل.
- **في الـ prompt.** تضيف `build_system_prompt` سطراً لكل تصحيح (`example_line`)، تحت عنوان يقول إن تصحيح العائلة يغلب
  قائمة الكلمات المفتاحية.
- **العتبة.** القيمة 0.54 في `backend/app/settings.py` اختارها `eval/tune_corrections.py` (القرار F2):
  - يعيد تمثيل الاسترجاع الحقيقي في تشغيل RQ3 على قسم التطوير **dev** فقط (`replay_order` و`replay`): ترتيب خطوات
    التشغيل بالبذرة (seed) 42، وكل خطوة عادة تترك تصحيحاً، ويبقى الأقرب 3 تحت كل عتبة.
  - تأخذ `choose` **أصغر** عتبة لها أعلى نسبة من خطوات العادات التي يصلها تصحيح من عادتها نفسها. الأصغر أفضل لأن المثال
    الخاطئ قد يضر.
  - عند 0.54 تصل 8 من 12 خطوة عادة مؤهلة في dev إلى عادتها. ولا يُقرأ قسم الاختبار (test) أبداً.
  - المخرجات في `results/tune_corrections_20261225_192306/`.
  - الضبط الأقدم بالأزواج (0.4598، القرار F) ما زال يُعرض، لكنه لا يطابق طريقة الاسترجاع في التشغيل.
- **برامج التقييم.** يطفئ `run_rq1` و`run_rq2` الذاكرة صراحة، ويقارن RQ3 بين إطفائها وتشغيلها.

### تحويل العملات (§4 وD10 و§7.3)

- الملف `services/currency.py`. لكل عملة قيمة بالليرة الجديدة (`_in_new_syp`):
  - القديمة ↔ الجديدة سعر ثابت: 1 جديدة = 100 قديمة؛
  - الدولار يستعمل `usd_rate` الخاص بالعائلة (ليرات جديدة مقابل دولار واحد)، ويضبطه مسؤول.
- **المصاريف.** تحوّل `to_base` كل مصروف إلى العملة الأساسية. يُخزَّن `amount` و`amount_base` معاً، ومعهما
  `rate_to_base`، فلا يغيّر تبدّل السعر لاحقاً المصاريف القديمة. وكل مجموع هو على `amount_base` (`services/reports.py`).
- **الأداة `convert_currency`.** تحوّل `convert_for_family` بين أي عملتين. السعر موجود في النتيجة، فالرقم الذي يذكره
  الوكيل له سند.
- من دون سعر للدولار، التحويل الذي يحتاج إليه جوابه `missing_fields`.

---

## 5. سكربتات التقييم

تعمل كلها من جذر المستودع في `backend/.venv` بالشكل `python -m eval.<name>`. الاستثناء هو سكربتات `gp1_*` الثلاثة التي
تعمل في `venv` الجذر الخاص بمشروع التخرج 1. الأوامر الرسمية في `eval/README.md`.

| السكربت | ماذا يفعل أو يقيس | المخرجات |
|---|---|---|
| `eval/generate_eval_db.py` | السجلات المحايدة، ثم قاعدتا تقييم المشروع 2 والمشروع 1 (§9.2) | `data/eval/generated/` (غير متتبَّع في git) |
| `eval/gp1_build.py` | قاعدة تقييم مشروع التخرج 1 وChromaDB الخاص به، بكود المشروع 1 نفسه | `data/eval/generated/` |
| `eval/questions.py` | أنواع الأسئلة الرقمية الـ 10 وأجوبتها المرجعية بـ pandas | يستعمله `run_rq2` |
| `eval/scoring.py` | المصحّح الرقمي المشترك بين النظامين (§9.3) | تستعمله برامج التشغيل |
| `eval/run_rq2.py` | **RQ2:** الأسئلة الرقمية نفسها على الوكيل وعلى مشروع التخرج 1، وعلى السجلات نفسها | `results/rq2_<timestamp>/` |
| `eval/gp1_answer.py` و`gp1_http.py` | جانب مشروع التخرج 1 في RQ2، وتسجيل طلباته إلى Groq | يقرؤها `run_rq2` |
| `eval/run_rq1.py` | **RQ1:** `gpt-oss-120b` مقابل `gpt-oss-20b` في الوكيل نفسه: المصاريف في خطوة واحدة، والمحادثات عبر `run_turn` | `results/rq1_<timestamp>/` |
| `eval/expectations.py` | استدعاءات الأدوات المتوقعة (الصارمة والمتساهلة) للحكم على عناصر RQ1 | يستعمله `run_rq1` |
| `eval/rq1_summary.py` | ملخص RQ1 لكل مصدر، مع اختبار McNemar الدقيق | `summary.json` و`summary.md` في مجلد التشغيل |
| `eval/build_rq3.py` | يبني سلاسل تصحيحات RQ3 من البيانات المراجَعة | `data/eval/correction_sequences.jsonl` |
| `eval/run_rq3.py` | **RQ3:** ذاكرة التصحيحات مطفأة مقابل مشغَّلة، على عادات عائلية مخفية (ترتيب البذرة 42) | `results/rq3_<timestamp>/items.jsonl` والملخص |
| `eval/rq3_summary.py` | ملخص RQ3: الإطفاء مقابل التشغيل | في مجلد التشغيل |
| `eval/tune_corrections.py` | يضبط `CORRECTIONS_MAX_DISTANCE` على قسم dev من RQ3 (بـ Ollama فقط) | `results/tune_corrections_<timestamp>/` |
| `eval/check_truncation.py` و`gp1_truncation.py` | هل ينقطع مُحلِّل (parser) مشروع التخرج 1 عند `max_tokens=200` على `gpt-oss-120b` (§3.1) | `results/gp1_truncation_<timestamp>/` |
| `eval/datasets.py` | مفردات التوسيم في `data/eval/` وفحوصها ودوال تحميلها وملف manifest | `data/eval/manifest.json` |
| `backend/scripts/smoke_groq.py` و`measure_tokens.py` و`api_smoke.py` و`run_scenarios.py` | قياسات تطوير على Groq الحقيقي (§13) | `backend/data/measurements/` (غير متتبَّع في git) |

يتأكد `run_rq3` قبل أن يعمل أن `backend/app` يطابق العلامة `eval-agent-v2`.

---

## 6. الاختبارات

| أين | ماذا | كيف تشغّلها |
|---|---|---|
| `backend/tests/` | الخدمات، والأدوات، والصلاحيات عبر الـ API، وحلقة الوكيل مع نموذج وهمي (`fake_llm.py`)، وعميل النموذج، وسند الأرقام، والتأكيد، والذاكرة، والتصحيحات، والعملات، والسكربتات | من الجذر: `backend\.venv\Scripts\python -m pytest` |
| `eval/tests/` | البيانات، والمصحّحات، وبرامج التشغيل والملخصات، وباني RQ3، والضبط | الأمر نفسه (يجمع `pytest.ini` المجلدين) |
| `backend/tests/test_integration.py` | مع Ollama وChromaDB الحقيقيين؛ عليه العلامة `integration` ولا يعمل افتراضياً | `backend\.venv\Scripts\python -m pytest -m integration` |
| `web/src/**/*.test.ts(x)` | الصفحات والمكونات وعميل الـ API مع fetch وهمي (Vitest) | `cd web` ثم `npm test` |

- لا يستدعي أي اختبار Groq. يستبعد `pytest.ini` اختبارات `integration` ولا يجمع `baseline/tests` أبداً.
- وقت كتابة هذا الدليل:
  - pytest: نجح 1253، واستُبعد 2؛
  - الويب: 76 اختباراً في 11 ملفاً.
- يشغّل الفحص الآلي (`.github/workflows/ci.yml`) المجموعتين عند كل push إلى `gp2-agent` و`comments-app`.

---

## 7. أسئلة متوقعة من اللجنة

1. **كيف تمنعون النموذج من اختراع الأرقام؟**
   - يأتي كل رقم من استعلام SQL داخل أداة (D3).
   - تفحص `ungrounded_numbers` أرقام الرد مقابل نتائج الأدوات، مع طلب إصلاح واحد.
   - الكود: `backend/app/agent/grounding.py`، و`run_turn` في `agent/loop.py`.
2. **هل يستطيع النموذج حذف مصروف وحده؟**
   - لا. تنشئ `delete_expense` عملية `PendingAction` فقط.
   - لا ينفذها إلا زر أو «اي» واضحة، عبر `execute_action`.
   - الكود: `services/pending.py`، `agent/confirm.py`.
3. **ماذا لو خمّن النموذج رقم مصروف؟**
   - ترفض `_require_known_id` أي رقم لم يظهر في المحادثة.
   - الكود: `tools/dispatch.py`، `agent/memory.py:known_expense_ids`.
4. **هل يستطيع عضو أن يرى مصاريف عضو آخر إذا سأل الوكيل؟**
   - لا. يأتي الدور من رمز الدخول، وتفحصه الخدمات.
   - البحث مقيَّد بـ `scope_filter`.
   - الكود: `services/expenses.py:_load_expense`، و`resolve_member_filter`، و`rag/vector_store.py`.
5. **لماذا حلقة مكتوبة باليد وليس إطار عمل (framework)؟**
   - يجب أن يمكن تتبع كل خطوة وتسجيلها (`tool_log` و`llm_calls`).
   - الحلقة نحو 200 سطر من بايثون العادي.
   - الكود: `agent/loop.py:run_turn`.
6. **ماذا يحدث عندما يفشل Groq أو يحدّ المعدل؟**
   - تُعاد المحاولة بعد انتهاء المهلة وأخطاء 5xx و429، مع انتظار يتزايد (backoff).
   - يبقي محدِّدٌ الطلبات تحت حد الرموز في الدقيقة.
   - بعد المحاولة الأخيرة يحصل المستخدم على اعتذار، ولا ينهار التطبيق أبداً.
   - الكود: `llm/client.py:GroqClient.chat`، و`RateLimiter`.
7. **ماذا لو توقف Ollama أو ChromaDB؟**
   - تبقى المصاريف تُسجَّل، ويجيب البحث `not_available`.
   - لا تعيد ذاكرة التصحيحات شيئاً، ويعرض `/health` الحالة `degraded`.
   - الكود: `api/deps.py:get_rag`، `services/expenses.py:index_expense`، `main.py`.
8. **كيف تُعرف «نعم» بلا نموذج؟**
   - بقوائم كلمات ثابتة بعد التطبيع، مع 4 كلمات على الأكثر وبلا أرقام.
   - النفي لا يكون نعم أبداً.
   - الكود: `agent/confirm.py:classify`.
9. **كيف تتعلم ذاكرة التصحيحات، وكيف اختيرت 0.54؟**
   - تعديل مصروف أنشأه الوكيل يسجّل تصحيحاً.
   - الرسائل المشابهة تسترجعه إلى الـ prompt.
   - القيمة 0.54 هي أصغر عتبة تعطي أكبر عدد من خطوات العادات الواصلة إلى عادتها، في إعادة تمثيل على قسم dev.
   - الكود: `services/corrections.py`، `eval/tune_corrections.py`.
10. **كيف تعاملون العملات؟**
    - القديمة ↔ الجديدة ثابتة على 100، والدولار بسعر العائلة.
    - يحتفظ كل مصروف بـ `rate_to_base` الخاص به.
    - الكود: `services/currency.py`.
11. **كيف تكون المقارنة مع مشروع التخرج 1 عادلة؟**
    - تدخل السجلات نفسها إلى القاعدتين، والأسئلة نفسها، والمصحّح واحد ومستقل.
    - يعمل مشروع التخرج 1 بلا تغيير.
    - الكود: `eval/generate_eval_db.py`، `eval/run_rq2.py`، `eval/scoring.py`.
12. **كيف يتذكر الوكيل السياق في مثل «امسح التاني»؟**
    - تُرسل رسائل العضو الأخيرة ومع كل رد ملخص أدواته (أرقام المصاريف).
    - الكود: `agent/memory.py`.
13. **كيف تُحمى كلمات السر والجلسات؟**
    - تستعمل كلمات السر bcrypt بـ 12 دورة.
    - يُقفل الدخول بعد 5 محاولات فاشلة.
    - رموز الدخول JWT تحمل رقم العضو فقط، ويُقرأ الدور من قاعدة البيانات في كل مرة.
    - الكود: `auth/passwords.py`، `auth/tokens.py`، `services/accounts.py:login`.
14. **ماذا تعيد كل أداة عندما يوجد خطأ؟**
    - دائماً `{"ok": false, "error": {"code", "message"}}`، برموز مثل `missing_fields` و`forbidden` و`not_found`
      و`confirmation_required`، فيستطيع النموذج أن يتصرف.
    - الكود: `tools/dispatch.py:dispatch`، `services/errors.py`.
15. **كيف يُنشر النظام ويُختبر؟**
    - يشغّل Docker Compose الخدمات api وchroma وweb، ويبقى Ollama على الجهاز المضيف.
    - يشغّل GitHub Actions اختبارات pytest، واختبارات الويب وبناءه، وبناء Docker، وفحص `/health`.
    - الكود: `docker-compose.yml`، `.github/workflows/ci.yml`، وARCHITECTURE §1.1.
