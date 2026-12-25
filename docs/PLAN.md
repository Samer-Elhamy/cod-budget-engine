# محرك قرار ميزانية إعلانات متاجر COD — خطة المشروع (المرجع)

> هذا الملف هو مرجع التنفيذ كما كتبه صاحب المشروع. لا تقسيم مراحل: المشروع كله يُبنى متكاملًا.

## 0. الفكرة
محرك واحد يقرر أسبوعيًا توزيع ميزانية الإعلانات على ad sets / مجموعات منتجات لمتاجر ملابس COD في مصر، آخذًا في الحساب: المخزون بالمقاس، رفض الاستلام والمرتجعات، الكاش.

ثلاثة أجزاء، لكل مهمة صاحب واحد:
- **Operations Research**: أي شيء له معادلة (التوزيع الروتيني كله) بصفر توكنز.
- **فريق وكلاء ذاتي التنظيم** (LangGraph): التشخيص (ليه الربح وقع؟)، الإبداع (زوايا إعلانية وعروض)، تحويل رسائل العميل لقيود.
- **نظام توفير التوكنز** (Gateway فوق LiteLLM): 9 آليات على كل استدعاء LLM: cache keys، cascade (رخيص ثم أغلى)، ضغط، VOI (قيمة المعلومة قبل الاستدعاء)، ledger، عداد تكلفة (توكنز + embeddings + ضغط)، record/replay، halting، batching/dedupe.

يُباع بطريقتين على نفس المحرك ونفس الـ console: **أداة** (ميديا باير/وكالات ينفذون) و**خدمة مُدارة** (نحن ننفذ بموافقة العميل).

**قاعدة ثابتة:** الأرقام دائمًا من الكود، لا من الـ LLM. الوكيل لا يحسب ميزانية ولا يتجاوز المدقق (validator).

## 1. تعريف الجاهزية
### المحرك والبحث
- محرك OR: التقدير (PyMC)، MILP (HiGHS)، التخطيط المتدحرج (MPC)، المدقق. يغلب خطوط الأساس A وA2 في اختبار H3 المسجل مسبقًا. كل الاختبارات ناجحة. نتائج H1–H4 مسجلة حتى لو سلبية، مع factorial ومنحنى Pareto.
- التشخيص: يُقيَّم على أسباب مختومة (sealed) منفصلة عن الأسباب المعروفة؛ الـ prompts تتجمد قبل فتح المجموعة المختومة؛ كل تشغيل له record/replay.
- نظام التوفير: الآليات التسعة + عداد تكلفة كامل + قياس التوفير بارد ودافئ (cold/warm cache).

### المنتج
- موقع منشور وشغال من أول يوم ويتحدث تلقائيًا: صفحة تعريفية، متجر تجريبي، صفحة حالة النظام. كل النسخ المبسطة (stubs) تُستبدل بالأجزاء الحقيقية.
- Console واحد multi-tenant: تسجيل دخول، عزل بيانات كل متجر (Postgres RLS)، توصيات مع السبب، طابور موافقة، سجل تغييرات، تصدير قائمة تغييرات لـ Ads Manager.
- إدخال بيانات بدون Meta API: CSV وGoogle Sheets، WooCommerce وEasyOrders وShopify، Bosta، رفع تقارير Meta وTikTok. حذف البيانات الشخصية عند المحول (Presidio + recognizers عربية).
- تقرير شهري تلقائي: الربح بعد الرفض والشحن، الكاش المحصل، حالات نفاد مخزون تم تجنبها، مقارنة holdout.
- التشغيل: سيرفر، إدارة أسرار، نسخ احتياطي، CI، يعدّي مجموعة اختبارات prompt injection.

### الجاهزية التجارية (خارج الكود — قوالب + سجل فجوات)
كيان قانوني/MoU مع حاضنة؛ Meta Business Verification وApp Review؛ عقد خدمة؛ DPA حسب قانون 151 لسنة 2020؛ حد أقصى للمسؤولية؛ check-list للخروج؛ شيت تسعير واقتصاد موحد (الكريتيف، الواتساب، التوكنز، الطاقة الاستيعابية، حساسية الإلغاء)؛ 20 مقابلة مسجلة؛ 2 pilot مدفوعين (14 يوم، ساعات وهامش، نية تجديد مكتوبة).

### المناقشة
سيناريو مناقشة على تكوين مجمد مع شاشة "ماذا لا يثبت هذا". سجل مخاطر: أي بند لم يكتمل = "فجوة معلنة".

### قرارات قبل البدء
هامش عدم الدونية M=0.05؛ عائلتا الاختبار (القسم 6)؛ المشرف أو شخص خارج مسار الوكلاء يكتب الأسباب المختومة؛ الكيان القانوني؛ آلية نسبة من صرف الإعلانات في الخدمة المدارة.

## 2. المعمارية
```
ingest (CSV/Sheets, Woo/EasyOrders/Shopify, Bosta, Meta/TikTok reports)
  -> Presidio PII removal -> Postgres RLS -> PyMC estimate -> MILP (HiGHS) + MPC -> Validator
  -> Console (approval + log) -> manual execution or API after approval
MILP -> Trigger?  ; client messages -> injection guard -> Trigger
Trigger yes -> LangGraph team (tools call MILP) -> Gateway (LiteLLM) ; team -> Console
```

### Walking skeleton
- الأساس: fastapi/full-stack-fastapi-template (FastAPI + React + Postgres + auth + Docker). واجهة عربية RTL.
- النشر: الواجهة على Netlify (preview لكل PR)، الـ backend وPostgres على Render/Fly/VPS بـ Docker Compose. كل push على main ينشر بعد نجاح CI.
- صفحات: تعريفية (المساران، زر واتساب، فورم حجز demo)؛ دخول بأدوار (store_owner, media_buyer, operator, admin)؛ متجر تجريبي (12 أسبوع من المحاكي)؛ رفع CSV (schema + فحص + أخطاء واضحة)؛ لوحة المتجر (مبيعات، رفض، مخزون بالمقاس، كاش)؛ خطة الأسبوع (توزيع لكل ad set مع السبب، A2 أولًا ثم MILP، موافقة/رفض في سجل التغييرات)؛ "اسأل الفريق" (D0 قواعد ثم الفريق، مع سجل الوكلاء والتوكنز)؛ التجارب (A, A2, B ورسوم)؛ التقرير الشهري HTML/PDF؛ حالة النظام.
- قواعد: API ثابت من contracts/؛ feature flags (ENGINE=a2|milp, TEAM=d0|s|s_plus)؛ `make seed`؛ `docker compose up` واحد؛ Playwright smoke بعد كل نشر (دخول -> رفع CSV -> خطة -> موافقة)؛ الأسرار في env فقط؛ لا بيانات عملاء حقيقية على الـ demo.

### هيكل الـ repo
```
contracts/   JSON schemas: state, decision, constraints, causes, diagnosis
sim/         daily simulator + hidden causes + CRN (common random numbers)
core/        estimate.py, milp.py, mpc.py, validator.py, baselines.py, reference.py
agents/      orchestrator, roles, critic, tools (OR), scoring, halting, D0, F, F+
gateway/     LiteLLM wrapper, cache keys, cascade, compression, VOI, ledger, cost, replay
connectors/  store_adapter.py, csv_sheets, woocommerce, easyorders, shopify, bosta, meta, google, tiktok_csv
privacy/     presidio + Arabic recognizers
backend/     FastAPI, RLS, celery, encryption, audit, feature flags
frontend/    React Arabic RTL
deploy/      docker-compose, netlify.toml, render/fly config, seed data, smoke e2e
experiments/ preregistration, runners, stats (bootstrap, Bretz, factorial), plots
tests/       unit, contracts, red-team injection, VCR fixtures
docs/        decisions, math-model, saas-brief, risk-register
```

## 3. النموذج الرياضي
### أ. ربط ad sets بالمنتجات
- متغير القرار x_g لكل ad set. الصرف على المنتج: x̃_i = Σ_g M_ig x_g. M من أحداث Purchase بـ content_ids وقواعد تسمية الـ ad sets.
- التغطية: ≥70% من الأوردرات منسوبة لـ ad set، وإلا fallback لنموذج تجميعي على مستوى الحساب.
- G_max = floor(B / x_learn)، x_learn ≈ 50·CPA أسبوعيًا. لو G_max صغير: القرار = تدوير المنتجات داخل product sets.
- أي تعديل ميزانية حده الأقصى 20–30% (تجنب learning phase).
- شرط قبول العميل: حد أدنى للصرف الشهري ولعدد المنتجات.

### ب. الرفض والربح
- r_{i,t} = r_i^0 + ρ_i (1 − exp(−x̃_{i,t}/κ^r_i)) ؛ κ^r منفصل عن κ الطلب؛ r يُقدَّر فقط من أوردرات تجاوزت أقصى مدة توصيل؛ نفس r في كل المعادلات.
- هامش الوحدة: m_{i,t} = (1 − r_{i,t})[p_i(1 − d_i)(1 − φ) − c_i] − h_i − r_{i,t} k_i
  (p سعر، d خصم، φ عمولة/رسوم تحصيل، c تكلفة، h شحن ذهاب، k تكلفة الرفض/المرتجع)

### ج. الطلب والمقاسات والمخزون
- adstock: A_{i,t} = x̃_{i,t} + λ_i A_{i,t−1}
- الطلب: D_i = (b_i + a_i(1 − exp(−A_i/κ_i))) · g(d_i)
- الخصم d ∈ {0, 0.1, 0.2, 0.3}، g(d) = min((1 − d)^(−ε), g_max)؛ ε له prior حسب الفئة مع حدود حساسية؛ الخصم أساسًا لتصريف الراكد بقيمة v_i.
- المبيعات بالمقاس: S_ij,t ≤ I_ij,t (قيد في MILP)؛ S_ij ≤ w_ij D_i (1 − ρ^size · 1[مقاس أساسي خلص]).
- المخزون: I_ij,t+1 = I_ij,t − S_ij,t + R_ij,t + r_{i,t−L_r} S_ij,t−L_r + مرتجع بعد التسليم (14 يوم).

(الأقسام التالية من الخطة — 4 فما بعدها بما فيها القسم 6 عائلتا الاختبار — لم تُرفق؛ التنفيذ يستنتجها: H1–H4 فرضيات مسجلة مسبقًا، H3 = عدم دونية/تفوق MILP على A وA2 بهامش M=0.05، تصحيح تعددية Bretz/graphical على عائلتين.)

## خطوط الأساس
- A: توزيع متساوٍ / ثابت على آخر أسبوع.
- A2: قواعد الميديا باير (زود الرابح بـ 20%، اقفل ROAS < عتبة، إلخ).
- B: المحرك (MILP + MPC).
- D0: تشخيص بقواعد؛ S / S+: الفريق ذاتي التنظيم؛ F / F+: تنويعات الفريق للمقارنة (factorial).

## سياسة الموديلات
كل استدعاءات LLM عبر الـ gateway على موديلات رخيصة افتراضيًا (مثل gpt-4o-mini / gemini-flash / deepseek / مجاني محلي عبر Ollama)، مع cascade لموديل أعلى فقط عند فشل التحقق. كل شيء يعمل أيضًا بدون مفاتيح API (وضع replay/fake) حتى تنجح الاختبارات وCI دون تكلفة.
