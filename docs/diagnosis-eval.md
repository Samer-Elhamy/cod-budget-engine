# تقرير تقييم التشخيص (Diagnosis Eval)

> **الفرع:** `cursor/demo-engine-fixes-and-vercel` — التاريخ: 2026-12-25
> **المصدر:** تشغيل أوفلاين لـ `agents/eval_diagnosis.py` (النتائج في `agents/eval_results.json`)

---

## 1) نتائج الأسباب المعروفة (Known Causes)

تم إعادة تشغيل التقييم أوفلاينًا بالكامل عبر مزوّد الوهمي (`GATEWAY_FAKE_ONLY=1` — fake/replay، بدون أي استدعاءات شبكة حقيقية).

### الدقة الإجمالية للسبب المعروف (known-cause accuracy)

| المقياس | القيمة |
|---|---|
| عدد الحالات (fixtures) | 5 |
| دقة معرفة السبب المعروف (D0 مُسقَط على معرّفات `sim/causes_known.json`) | **1.0 (5/5 = 100%)** |
| دقة top-1 لقواعد D0 نفسها | 1.0 (5/5) |
| استدعاء (recall) فريق S على الأسباب المعروفة | 0.6 (3/5) |

### تفاصيل كل حالة (طبقة D0)

| الحالة | السبب المعروف المرتبط | top-1 المتوقع | top-1 المتنبَّأ به | إصابة D0 | إصابة السبب المعروف |
|---|---|---|---|---|---|
| `courier_delay_refusal` | `courier_delay_refusal` | `reject_rate_up` | `reject_rate_up` | ✅ | ✅ |
| `creative_fatigue_roas` | `creative_fatigue` | `profit_drop` | `profit_drop` | ✅ | ✅ |
| `size_stockout_pressure` | `size_stockout_pressure` | `profit_drop` | `profit_drop` | ✅ | ✅ |
| `competitor_discount` | `competitor_discount` | `low_roas` | `low_roas` | ✅ | ✅ |
| `cash_pressure` | `price_change` | `cash_pressure` | `cash_pressure` | ✅ | ✅ |

### ملاحظات فريق S (الاستدعاء)

المتنبئ في وضع S أرجع معرّفات بأسلوب القواعد (`reject_rate_up`, `stock_out`) في كل الحالات، والاستدعاء يُحسب عبر خريطة `_S_TO_KNOWN`:
- إصابات: `courier_delay_refusal`، `creative_fatigue`، `size_stockout_pressure` (3/5).
- إخفاقات: `competitor_discount`، `price_change` (لم تُغطَّى بخرائط المعرّفات الرجوعية).
- **ملاحظة مهمة:** مزوّد الوهمي يُصدر معرّفات قواعد وليس معرّفات المحاكاة الحرفية؛ مطابقة المعرّفات الحرفية مباشرة (literal sim-id match) تعطي precision/recall = 0.0 — وهذا متوقع وليس خللًا.

---

## 2) مجموعة الأسباب المختومة (Sealed Causes) — لا تزال في الانتظار

الحالة: **`pending_supervisor_input`** — بانتظار المدخلات من المشرف.

- الملف `sim/causes_sealed.json` **غير موجود** وهو مُستثنى من Git (gitignored)، و**لم يُفتح أو يُنشأ** التزامًا بالتعليمات.
- لا يمكن حساب دقة الأسباب المختومة قبل أن يوفر المشرف المجموعة المختومة.
- هذا يعني أن قيمة `H4_diagnosis` في `experiments/results/summary.json` (placeholders: `placeholder_accuracy_known` / `placeholder_accuracy_sealed`) **لا تزال قديمة** — عدّلها فقط بعد اكتمال المجموعة المختومة.

**أرقام ينبغي لمالك التجارب (experiments owner) نسخها لاحقًا إلى `experiments/results/summary.json`:**

```json
"H4_diagnosis": {
  "note": "Known-cause accuracy offline (fake provider); sealed pending supervisor",
  "accuracy_known": 1.0,
  "n_fixtures_known": 5,
  "s_team_known_recall": 0.6,
  "accuracy_sealed": null,
  "sealed_status": "pending_supervisor_input"
}
```

> ⚠️ لا تنسخ القيم الآن كما هي نهائية بلا بديل: يجب إعادة التشغيل بعد وصول المجموعة المختومة لتحديث `accuracy_sealed`.

---

## 3) حالة تجميد البرومبتات (Prompts Freeze)

- الملف `agents/prompts/FROZEN.lock` **موجود** ⇒ البرومبتات **مجمّدة** ولم يُعدّل عليها شيء في هذه الجلسة.
- التحقق من الانحراف (`verify_frozen()`): **لا أخطاء انحراف** (`prompt_drift_errors: []`)، أي أن البرومبتات على القرص مطابقة لنسخة التجميد.
- أي تغيير مستقبلي على البرومبتات يتطلب فك التجميد رسميًا أولًا.

---

## 4) تنبيه: نتائج مزوّد الوهمي ليست نتائج نماذج حقيقية

جميع الأرقام أعلاه صادرة من **`fake/replay` (GATEWAY_FAKE_ONLY)** — مزوّد محاكاة حتمي بدون أي استدعاء لنموذج لغوي حقيقي.

- هذه **ليست** درجات نماذج حية (live-model scores) ولا يمكن تعميمها على أداء نموذج فعلي.
- هدفها التحقق من صحة قواعد D0 والخرائط وخط أنابيب التقييم فقط.
- التقييم الحقيقي ضد نموذج حي يتطلب تشغيل البوابة بمزوّد فعلي ويُنفَّذ لاحقًا في مرحلة منفصلة.
