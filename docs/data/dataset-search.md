# Dataset search — Egyptian COD apparel ad-budget engine

**الخلاصة:** لا يوجد في المصادر العامة ملف واحد **حقيقي** يجمع إعلانات Meta على مستوى ad set + طلبات COD ملابس بمقاسات + مخزون + رفض استلام لمتجر مصري. أقرب حل عملي: **مولّد [ecommerce-simulator](https://github.com/Meetpanchal58/ecommerce-simulator)** (صرف إعلانات + attribution + مخزون SKU + RTO) للتدريب والـ backtest، مع **طبقة مصر** من [Egypt E-Commerce Simulation](https://www.kaggle.com/datasets/osamahegazy/egypt-e-commerce-simulation-dataset) و**سلوك رفض/مرتجع** من [India Orders & Returns](https://www.kaggle.com/datasets/abirambharathisa/india-e-commerce-orders-and-returns-2024-2026)، والمحاكي المدمج في `sim/` للحقيقة الأرضية واختبارات H1–H4.

تاريخ البحث: 2025-12-25. مصادر: Kaggle، Hugging Face، UCI، data.gov، GitHub، أوراق أكاديمية (بدون تحميل بيانات كبيرة).

---

## 1. ما يحتاجه المحرك (من `contracts/state.schema.json` و `docs/PLAN.md`)

### حقول `StoreWeekState` / `history_row`

| حقل المخطط | الدور في النموذج |
|------------|------------------|
| `ad_sets` + `spend_last_week` | قرار الميزانية الأسبوعي، عقوبة learning phase |
| `history.spend`, `impressions`, `clicks` | adstock، CPA، تقدير الطلب |
| `history.orders`, `delivered`, `refused`, `returned`, `revenue` | رفض COD، هامش الوحدة، كاش محصّل |
| `history.size_sales` | قيود MILP على المقاسات ونفاد المخزون |
| `products.price`, `unit_cost`, `ship_cost`, `refusal_cost`, `cod_fee_rate`, `discount_options`, `sizes`, `core_sizes`, `size_weights` | الربح، الخصم، المخزون |
| `attribution.matrix`, `coverage` | ربط ad set ↔ منتج (≥70% أو وضع تجميعي) |

### حقول الإدخال عبر CSV (`connectors/csv_sheets.py`)

- طلبات: `order_id`, `order_date`, `product_id`, `size`, `quantity`, `total`
- مخزون: `product_id`, `size`, `quantity`
- إعلانات: `ad_set_name`/`ad_set_id`, `date`, `spend` (+ اختياري `content_ids`)
- شحنات: `order_id`, `status` (مثل delivered/refused), `delivered_at`

**لا يكفي لـ PyMC/MILP:** بيانات إعلانات فقط، أو طلبات فقط، أو كوبونات دون SKU/مقاس، أو بدون ربط spend → منتج.

---

## 2. بيئة التحميل المحلية (فحص بدون أسرار)

| أداة | الحالة |
|------|--------|
| `kaggle` على PATH | `C:\Users\Samer\.local\bin\kaggle.bat` يشغّل **Hermes** (`hermes -p kaggle %*`) وليس عميل Kaggle الرسمي — `kaggle --version` لا يعطي إصدار Kaggle API. |
| حزمة Python `kaggle` | **غير مثبتة** (`pip show kaggle` → not found). |
| `~\.kaggle\kaggle.json` | **موجود** (المحتوى لم يُطبع). بدون تثبيت الحزمة الصحيحة قد لا يعمل التحميل. |
| `huggingface_hub` | مثبت **1.16.4** (الإصدار الحالي على PyPI أعلى). |
| `hf auth whoami` | **Not logged in** في هذه الجلسة. |
| متغيرات `HF_TOKEN` / `HUGGING_FACE_HUB_TOKEN` | غير معيّنة في shell هذه الجلسة. |

**إصلاح مقترح قبل موافقة التحميل:**

```powershell
pip install kaggle
# استخدم python -m kaggle أو مسار pip بعد التثبيت؛ تجنب kaggle.bat الحالي إن كان يوجّه لـ Hermes
python -m kaggle --version
```

```powershell
hf auth login
hf auth whoami
```

---

## 3. جدول المرشحين (مرتّب حسب ملاءمة المشروع)

الرموز: ✓ موجود بشكل صريح · ~ جزئي/يُشتق · ✗ مفقود · **Synth** = بيانات اصطناعية/محاكاة · **Real** = تجاري/حقيقي مُعتّم

| Rank | الاسم | URL | ترخيص | الحجم (تقريبي) | الزمن / الجغرافيا | حقول مهمة | (أ) تقدير طلب/رفض/adstock | (ب) KB حالات | (ج) backtest أسبوعي |
|:---:|---|---|--------|--------|-------------------|-----------|:--:|:--:|:--:|
| **1** | **E-commerce Simulator** | [GitHub](https://github.com/Meetpanchal58/ecommerce-simulator) · [HF Meet58/ecommerce-simulator](https://huggingface.co/datasets/Meet58/ecommerce-simulator) · [Kaggle meet58/ecommerce-simulator-large](https://www.kaggle.com/datasets/meet58/ecommerce-simulator-large) | **MIT** (مولّد) | small: أيام–أسابيع (مولّد)؛ full/large: حتى **~2.7 GB+** | Synth؛ متجر أزياء **هندي** (INR) | ✓ spend/impressions/clicks · ✓ campaigns/adset-like · ✓ attribution · ✓ sales + **RTO** · ✓ SKU **size** · ✓ inventory · ✓ price/discount · ~ COD (payment_method) | **نعم** (الأقرب لمسار كامل) | **نعم** (`support_contacts`, `sale_events`, أسباب إرجاع) | **نعم** (تجميع أسبوعي + سياسة ميزانية) |
| **2** | **India E-commerce Orders & Returns** | [Kaggle](https://www.kaggle.com/datasets/abirambharathisa/india-e-commerce-orders-and-returns-2024-2026) | **CC0** | **~61 MB** CSV؛ 165k سطر منتج | **Synth**؛ 2024-01 – 2026-09؛ الهند | ✓ fashion · ✓ COD/RTO/returns · ✓ خصم/شحن · ~ مقاس (تحقق من أعمدة size في الـ 56 عمود) · ✗ إعلانات · ✗ مخزون لحظي · ✗ attribution ad set | **جزئي** (r₀، ε خصم، رفض COD) | **نعم** (أنماط موسمية، أسباب إرجاع) | **لا** بدون spend مرتبط |
| **3** | **Egypt E-Commerce Simulation** | [Kaggle osamahegazy](https://www.kaggle.com/datasets/osamahegazy/egypt-e-commerce-simulation-dataset) | **CC BY-SA 4.0** | **~1.4 MB** (7 جداول) | **Synth**؛ سياق **مصري** (مدن، COD) | ✓ COD في Payment · ✓ orders/status · ✓ shipping_fee · ✓ stock_qty · ✓ unit_price · ✗ impressions/clicks · ✗ ad_set · ✗ size per line (غالباً) | **جزئي** (تسليم/إلغاء، ليس رفض باب) | **متوسط** (حالات طلب + دفع) | **لا** |
| **4** | **Public interaction with web ad campaigns** | [Kaggle rodrigolopezr](https://www.kaggle.com/datasets/rodrigolopezr/public-interaction-with-web-advertising-campaigns) | Other (غير محدد بدقة) | **~212 KB** (نتيجة مجمّعة) | 2021-09 – 2021-10؛ anonymized | ✓ date · ✓ **adset_id/name** · ✓ spend · ✓ impressions · ✓ clicks · ✓ conversions · ✗ SKU · ✗ رفض COD · ✗ مخزون | **جزئي** (adstock/CPA فقط) | ضعيف | **لا** (لا طلبات مرتبطة) |
| **5** | **H&M Personalized Fashion** | [Kaggle competition](https://www.kaggle.com/competitions/h-and-m-personalized-fashion-recommendations) · [HF mirror](https://huggingface.co/datasets/yodaiscool/hnm-fashion-recommendations-data) | **Non-commercial / academic** (شروط المسابقة) | **GB-scale** (31M+ معاملات) | **Real**؛ أوروبا؛ 2018–2020 | ✓ أزياء · ✓ سعر · ✓ طلبات · ✗ إعلانات · ✗ COD/RTO · ~ مقاس ضمن metadata مقيد | **جزئي** (طلب/سعر) | ضعيف | **لا** |
| **6** | **Brazilian E-Commerce (Olist)** | [Kaggle](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) | **CC BY-NC-SA 4.0** | ~100k طلب؛ عدة CSV | **Real**؛ البرازيل 2016–2018 | ✓ canceled/delivered · ✓ freight · ✓ payments · ✗ COD سائد · ✗ ads · ✗ size SKU | **جزئي** | متوسط | **لا** |
| **7** | **Pakistan Largest E-Commerce** | [Kaggle](https://www.kaggle.com/datasets/ranasagheerkhan/pakistans-largest-e-commerce-dataset) · [Open Data PK](https://www.opendata.com.pk/dataset/pakistan-largest-ecommerce-dataset) | © Original Authors (تحقق قبل إعادة النشر) | **~106 MB** | **Real(?)**؛ 2016–2018؛ باكستان | ✓ COD · ✓ fashion category · ✓ status Completed/Cancelled/Refund · ✗ ads · ✗ size · ✗ inventory | **جزئي** (COD vs إلغاء) | متوسط | **لا** |
| **8** | **ReturnIQ Ecommerce Returns** | [Kaggle](https://www.kaggle.com/datasets/abhaygupta619/returniq-ecommerce-returns) | (راجع بطاقة Kaggle) | 6 جداول؛ ~49k طلب | **Synth**؛ الهند 2024–2026 | ✓ COD · ✓ returns · ✓ shipping_fee · ✗ ads · ~ line-level بدون مقاس واضح | **جزئي** | **نعم** | **لا** |
| **9** | **NileCart Sales (Zero Grad)** | [Kaggle](https://www.kaggle.com/datasets/a7madmostafa/nilecart-sales) | (تعليمي؛ راجع البطاقة) | **~1.5k** سطر مبيعات | **Synth**؛ **القاهرة/مصر** 2024–2025 | ✓ EGP · ✓ profit/cost · ~ governorates · ✗ COD refusal · ✗ ads | ضعيف | ضعيف | **لا** |
| **10** | **UCI Online Retail II** | [UCI 502](https://archive.ics.uci.edu/dataset/502/online+retail+ii) | **CC BY 4.0** | **~43.5 MB** xlsx | **Real**؛ UK 2009–2011 | ✓ SKU · ✓ quantity · ✓ price · ✗ delivery/refusal · ✗ ads | ضعيف | ضعيف | **لا** |
| **11** | **Sales Conversion Optimization (FB ads)** | [Kaggle loveall](https://www.kaggle.com/datasets/loveall/clicks-conversion-tracking) | Other | **~60 KB** | anonymized | ✓ spend · ✓ impressions · ✓ clicks · ✓ conversions · ✗ منتجات ملابس | جزئي | ضعيف | **لا** |
| **12** | **HF akashpadhiyar/ecommerce-sales** | [HF](https://huggingface.co/datasets/akashpadhiyar/ecommerce-sales) | (راجع البطاقة) | **1k** صف | Synth؛ الهند | ✓ COD · ✓ fashion SKUs · ✓ refused/cancelled status · ✗ ads | ضعيف (صغير جداً) | نعم (عينة) | **لا** |
| **13** | **Egypt retail analysis (GitHub)** | [hamzamohamed2002/Egypt-retail-analysis](https://github.com/hamzamohamed2002/Egypt-retail-analysis) | (مشروع تحليل؛ **ملفات CSV غير مرفقة** في الـ repo) | ~42k طلب (حسب README) | **Synth**؛ مصر 2024–2025 | ✓ COD إلغاء · ✗ ads · رابط بيانات غير واضح للتنزيل العام | — | من الوثائق فقط | — |
| **14** | **data.gov (US)** | [catalog](https://catalog.data.gov/dataset/?tags=e-commerce) | متنوع | إحصاءات مجمّعة | أمريكا | ✗ order-level COD apparel | ✗ | ✗ | ✗ |

### أوراق أكاديمية (بيانات غير مفتوحة للتحميل)

- Bandi et al., HBS WP 19-123: **2.5M+** معاملات متجر أزياء هندي مع **COD vs digital** و**returns/refusals** وSKU ومقاس/فئة — **لا ملف عام**؛ مفيد لمعايرة نسب رفض COD فقط.
- EMAC/JD.com وغيرها: نفس القصة — رؤى، لا pipeline.

---

## 4. التوصية الرئيسية

### المزيج المعتمد

1. **أساس التدريب والـ backtest:** `ecommerce-simulator` بحجم **small** مولّد محلياً (أسابيع، seed ثابت) أو نسخة **HF `small/`** فقط (~عينة صغيرة) — يغطي **كل أعمدة المخطط تقريباً** ما عدا `currency: EGP` وسلوك مصر الدقيق.
2. **معايرة إقليمية COD/مصر:** [Egypt E-Commerce Simulation](https://www.kaggle.com/datasets/osamahegazy/egypt-e-commerce-simulation-dataset) — تحويل أسعار/شحن إلى EGP، نسب COD، مدن التوصيل.
3. **معايرة رفض/مرتجع أزياء + COD:** [India Orders & Returns](https://www.kaggle.com/datasets/abirambharathisa/india-e-commerce-orders-and-returns-2024-2026) (CC0) — priors لـ `r₀`, تأثير الخصم، RTO.
4. **اختبارات المحرك والـ factorial (H3):** استمر في **`sim/`** (`make seed`, `sim/seed_demo.json`) — الحقيقة الأرضية معروفة و CRN.
5. **اختياري — شكل تقارير Meta فقط:** [Public interaction with web ad campaigns](https://www.kaggle.com/datasets/rodrigolopezr/public-interaction-with-web-advertising-campaigns) لاختبار محول `ad_spend`/`meta_report` بدون ادّعاء تدريب نموذج رفض.

**لماذا لا dataset مصري واحد؟** كل مجموعات مصر العامة إما **محاكاة BI** (بدون ad spend) أو **تحليل مشروع** بدون رابط تنزيل. سوق COD الملابس بالمقاس مرتبط بإعلانات Meta غير منشورة علناً.

---

## 5. تعيين الأعمدة → `StoreWeekState` (التوصية #1 + #3)

### 5.1 من `ecommerce-simulator` (تجميع أسبوعي ISO)

افترض `campaign_id` ≈ `ad_set_id` (أو تجمع campaigns إلى product-set واحد حسب `channel` + naming).

| مصدر | عمود المصدر | حقل المخطط |
|------|-------------|------------|
| `marketing_spend` | `date_hour` → `week_start` | `history.week_start` |
| `marketing_spend` | `campaign_id` | `history.ad_set_id`, `ad_sets.id` |
| `campaigns` | `campaign_name` | `ad_sets.name` |
| `marketing_spend` | `sum(spend)` per week | `history.spend`, `ad_sets.spend_last_week` |
| `marketing_spend` | `sum(impressions)` | `history.impressions` |
| `marketing_spend` | `sum(clicks)` | `history.clicks` |
| `marketing_attribution` | `credit_last_click` (أو linear) | بناء `attribution.matrix[g][product_id]` |
| `marketing_attribution` | تغطية الطلبات ذات لمسة | `attribution.coverage` |
| `sales` | `count(distinct order_id)` where status ∉ {Cancelled, RTO, …} | `history.orders` (تعريف يطابق المدقق) |
| `sales` | حالات `Delivered` | `history.delivered` |
| `sales` | `Returned to Origin`, `Undelivered` (COD) | `history.refused` |
| `sales` | `Returned`, `Refunded` after delivery | `history.returned` |
| `sales` | `sum(net_amount)` delivered | `history.revenue` |
| `sales` + `product_skus` | `size`, `quantity` by week | `history.size_sales` |
| `product_master` | `selling_price` / `price_history` | `products.price` |
| `product_master` | `unit_cost` | `products.unit_cost` |
| `sales` | `shipping_fee` (متوسط per product) | `products.ship_cost` |
| ثابت أو معايرة مصر | تكلفة إرجاع/RTO | `products.refusal_cost` |
| `sales` | نسبة رسوم COD من `net_amount` | `products.cod_fee_rate` |
| `price_history` / `promotions` | `discount_pct` → {0,0.1,0.2,0.3} | `history` discount + `decision.discounts` |
| `inventory_live` / `inventory_history` | `on_hand_qty` by `sku_id` → size | `products.sizes` |
| `product_skus` | توزيع مبيعات تاريخي | `products.size_weights`, `core_sizes` |

ثوابت الجلسة: `store_id` من hash المتجر، `currency: "EGP"` بعد تحويل INR→EGP (سعر صرف ثابت للتجربة فقط)، `budget_weekly` و `cash_available` من `marketing_plan.planned_spend` أو سياسة افتراضية.

### 5.2 من Egypt Simulation (طبقة EGP)

| مصدر | عمود | حقل |
|------|------|-----|
| `Order_Items` + `Products` | `product_id`, `quantity` | `history.orders` (بدون ad_set → صف واحد `aggregate` أو ad_set وهمي) |
| `Order` | `status` = Delivered / Canceled | `delivered` / مشتق `refused` إن وُجد mapping |
| `Payment` | `method` = Cash on Delivery | تصفية COD؛ `cod_fee_rate` prior |
| `Order_Items` | `unit_price`, `quantity` | `revenue` |
| `Products` | `stock_qty` | `products.sizes` (إن لم يُفصّل مقاس → وزع على مقاسات افتراضية من المحاكي) |
| `Order` | `shipping_fee` | `products.ship_cost` |

### 5.3 من India Orders & Returns (priors فقط — لا صف `history` مباشر بدون ads)

استخدم أعمدة مثل: `payment_method`, `order_status` / `is_returned` / RTO flags, `discount_percent`, `category` = Fashion, `size` (إن وُجد), `cod_fee`, `shipping_fee` لتقدير:

- `r₀`, `ρ`, `κ^r` على مستوى المنتج/الفئة
- حساسية الخصم `ε`
- نسب `refused` vs `returned` للتحقق من المحاكي

---

## 6. فجوات تبقى على المحاكي (`sim/`)

حتى مع المزيج أعلاه، **لا مصدر عام** يثبت معاً:

| فجوة | المعالجة |
|------|----------|
| ربط **حقيقي** Meta ad set ↔ `content_ids` لمتجر مصري | `sim/` + pilot؛ أو توليد attribution في ecommerce-simulator |
| **EGP** و تكاليف Bosta الفعلية | ثوابت من `docs/business/pricing-unit-economics` + Egypt sim |
| **عتبة تغطية attribution 70%** على بيانات حقيقية | قياس على pilot؛ fallback في المخطط |
| **causes_sealed** للتشخيص | `sim/causes_*.json` فقط |
| مقارنة MILP vs A2 بهامش **M=0.05** | `experiments/` على `sim` + CRN |
| إعادة نشر تجميعي لبيانات H&M / Olist NC | **لا** في منتج SaaS دون ترخيص تجاري |

---

## 7. قيود الترخيص وإعادة التوزيع

| مصدر | إعادة توزيع / SaaS |
|------|---------------------|
| ecommerce-simulator (MIT) | مسموح مع نسبة الترخيص؛ بيانات مولّدة حرّة |
| India Orders & Returns (CC0) | حرّ؛ آمن لملفات demo و KB |
| Egypt Simulation (CC BY-SA 4.0) | مشتقات **SA**؛ اذكر المصدر؛ تجنب إعادة بيع البيانات كما هي دون توافق |
| Olist (CC BY-NC-SA 4.0) | **Non-commercial** — لا تضمّن في منتج تجاري منشور |
| H&M Kaggle | **Non-commercial / academic** — تدريب داخلي بحذر؛ لا redistribution |
| Pakistan dataset | حقوق المؤلفين — تحقق قبل demo عام |
| Rodrigo Lopez ads | ترخيص "Other" — تحقق من بطاقة Kaggle قبل CI |

**سياسة المشروع (`docs/PLAN.md`):** لا بيانات عملاء حقيقية على الـ demo؛ أي KB عام يجب أن يبقى على بيانات CC0/MIT/مولّدة مع Presidio.

---

## 8. أوامر التحميل (تشغّل فقط بعد موافقتك — لم تُنفَّذ في هذا البحث)

### تثبيت أدوات

```powershell
pip install kaggle huggingface_hub
# بعد التثبيت، فضّل:
python -m kaggle datasets list -s "egypt e-commerce" --max-size 1MB
```

```powershell
hf auth login
```

### Kaggle (بعد إصلاح عميل Kaggle الحقيقي ووجود `kaggle.json`)

```powershell
# مصر — طبقة إقليمية (~1.4 MB)
python -m kaggle datasets download -d osamahegazy/egypt-e-commerce-simulation-dataset -p data/external/egypt-sim --unzip

# رفض/مرتجع أزياء COD (~61 MB)
python -m kaggle datasets download -d abirambharathisa/india-e-commerce-orders-and-returns-2024-2026 -p data/external/india-returns --unzip

# شكل تقارير إعلانات فقط (~212 KB)
python -m kaggle datasets download -d rodrigolopezr/public-interaction-with-web-advertising-campaigns -p data/external/meta-shape --unzip

# اختياري: نسخة كبيرة جداً — لا تُحمّل إلا للتجارب الثقيلة
# python -m kaggle datasets download -d meet58/ecommerce-simulator-large -p data/external/ecom-sim-kaggle
```

### مولّد متكامل (مفضّل بدل Kaggle large)

```powershell
pip install "ecommerce-simulator @ git+https://github.com/Meetpanchal58/ecommerce-simulator"
ecommerce-sim load --from 2025-06-01 --to 2025-09-30 --profile small --out data/external/ecom-sim-small
```

### Hugging Face (عيّنة صغيرة فقط)

```powershell
hf download Meet58/ecommerce-simulator --include "small/*" --local-dir data/external/hf-ecom-sim-small
```

### UCI (اختياري، ~44 MB)

```powershell
pip install ucimlrepo
python -c "from ucimlrepo import fetch_ucirepo; d=fetch_ucirepo(id=502); d.data.original.to_csv('data/external/uci_online_retail_ii.csv', index=False)"
```

### المحاكي المدمج (بدون تنزيل)

```powershell
# من جذر المشروع، بعد إعداد البيئة
make seed
```

---

## 9. استخدام معرفة الحالات (KB للوكلاء)

| مصدر | نوع المقطع | مثال استخدام |
|------|------------|----------------|
| `sim/causes_known.json` + تشغيلات | أسباب معروفة + KPI | تشخيص D0 / replay |
| `support_contacts.transcript_text` (ecom-sim) | نصوص دعم | retrieval لتشخيص "تأخر توصيل → رفض" |
| India returns `return_reason` | أسباب مرتجع | قوالب عربية مترجمة + metadata |
| Egypt sim `Order.status` + `Payment.method` | COD + إلغاء | حالات "عميل لم يدفع" |
| أوراق HBS COD | إحصاءات فقط | تبرير priors في `docs/math-model.md` |

لا تُدخل PII من أي CSV إلى KB عام دون Presidio (`privacy/`).

---

## 10. مراجع سريعة

- مخطط الحالة: `contracts/state.schema.json`
- خطة المنتج: `docs/PLAN.md` §3 (ربط ad sets، رفض، adstock، مقاسات)
- محاكي المشروع: `sim/engine.py`, `sim/config.py`
- أعمدة CSV: `connectors/csv_sheets.py`