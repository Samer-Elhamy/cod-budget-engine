"""Evidence-based number grounding for AI Agent outputs.

Validates numerical claims in agent prose and structured JSON outputs against
traceable evidence from tool results, state summaries, and (for constraint
translation) user messages.

Design guarantees:
- Safe Decimal handling (no Overflow on extreme exponents; extreme claims flagged).
- Valid JSON / structured responses are audited field-by-field and never corrupted.
- Unknown prose fields are audited; causes_ranked[].prob is validated in [0.0, 1.0].
- Metadata strings (ISO/slash dates, UUIDs, IDs) are excluded from numeric evidence.
- Only IDs present in known_ids or explicit safe short codes are skipped.
- Supports integers, leading-dot decimals, decimals, percentages (incl. spaces),
  EGP/USD currencies, negative values, Arabic loss cues, scale suffixes (k/M/B),
  scientific notation, ranges (with metric-compatibility), and Arabic-Indic digits.
- Prevents untyped (metric=None) evidence from grounding named business metrics.
- Enforces strict metric/source/type/unit scoping on constraint translation.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation, Overflow
from typing import Any

UNVERIFIED_MARKER = "[NUM?]"
_MAX_ABS_EXPONENT = 30

# 1-to-1 translation table so character offsets stay exact in the original text.
_NORMALIZE_TABLE = str.maketrans(
    {
        "\u0660": "0",
        "\u0661": "1",
        "\u0662": "2",
        "\u0663": "3",
        "\u0664": "4",
        "\u0665": "5",
        "\u0666": "6",
        "\u0667": "7",
        "\u0668": "8",
        "\u0669": "9",
        "\u06f0": "0",
        "\u06f1": "1",
        "\u06f2": "2",
        "\u06f3": "3",
        "\u06f4": "4",
        "\u06f5": "5",
        "\u06f6": "6",
        "\u06f7": "7",
        "\u06f8": "8",
        "\u06f9": "9",
        "\u066b": ".",  # Arabic decimal separator
        "\u066c": ",",  # Arabic thousands separator
        "\u066a": "%",  # Arabic percent sign
        "\u2212": "-",  # Unicode minus sign
    }
)

_METADATA_KEYS = frozenset(
    {
        "id",
        "store_id",
        "tenant_id",
        "product_id",
        "ad_set_id",
        "cause_id",
        "reason_code",
        "replay_id",
        "week_start",
        "generated_at",
        "created_at",
        "updated_at",
        "date",
        "order_date",
        "delivered_at",
        "currency",
        "status",
        "model",
        "model_used",
        "role",
        "agent",
        "step",
        "mode",
        "slug",
        "hash",
        "name",
        "ad_set_name",
        "product_name",
        "store_name",
        "note",
        "reason",
        "reason_ar",
        "evidence_ar",
        "recommendation_ar",
        "content_summary",
    }
)

_IDENTIFIER_SKIP_KEYS = frozenset(
    {
        "id",
        "store_id",
        "tenant_id",
        "product_id",
        "ad_set_id",
        "cause_id",
        "reason_code",
        "replay_id",
        "week_start",
        "generated_at",
        "created_at",
        "updated_at",
        "model",
        "model_used",
        "slug",
        "hash",
        "status",
        "mode",
        "role",
        "agent",
        "step",
    }
)

_CONSTRAINT_NUMERIC_FIELDS = frozenset(
    {
        "max_change_pct",
        "min_budget_per_adset",
        "max_budget_per_adset",
        "cash_floor",
        "max_discount",
    }
)
_CONSTRAINT_ID_LIST_FIELDS = frozenset({"excluded_ad_sets", "no_discount_products"})
_FRACTION_PCT_CONSTRAINTS = frozenset({"max_change_pct", "max_discount"})

_METRIC_ID_PREFIXES = (
    "budget", "spend", "profit", "roas", "cash", "revenue", "sales",
    "orders", "order", "discount", "price", "cost", "margin", "stock",
    "change", "reject", "refusal", "return", "min_budget", "max_budget",
)

# Arabic/English word-based percentage suffixes (run on normalized text without diacritics/tatweel).
_WORD_PCT_SUFFIX_AR_RE = re.compile(
    r"^\s*(?:في\s+ال(?:ميه|مايه)|ب?ال(?:ميه|مايه))(?![A-Za-z0-9_\u0621-\u064a\u0660-\u0669\u06f0-\u06f9])"
)
_WORD_PCT_SUFFIX_EN_RE = re.compile(r"^\s*(?:%|per\s*cent|percent|pct)\b", re.I)

# Arabic word-number normalization (for matching; original offsets are mapped back).
_AR_WORD_STRIP_CHARS = frozenset(
    "\u0640\u064b\u064c\u064d\u064e\u064f\u0650\u0651\u0652\u0653\u0654\u0655\u0656\u0657\u0658\u0659\u065a\u065b\u065c\u065d\u065e\u065f\u0670"
    "\u200b\u200c\u200d\u200e\u200f\ufeff\u00ad"
)
_AR_WORD_TRANS = {
    "\u0622": "\u0627", "\u0623": "\u0627", "\u0625": "\u0627", "\u0671": "\u0627",
    "\u0649": "\u064a", "\u0629": "\u0647", "\u0624": "\u0648", "\u0626": "\u064a",
    "\u06cc": "\u064a", "\u06a9": "\u0643",
}
_AR_UNITS: dict[str, int] = {
    "صفر": 0, "واحد": 1, "واحده": 1, "احد": 1, "احدي": 1,
    "اثنان": 2, "اثنين": 2, "اتنين": 2, "اثنا": 2, "اثني": 2, "ثنتين": 2, "اثنتين": 2,
    "ثلاثه": 3, "ثلاث": 3, "تلاته": 3, "تلات": 3,
    "اربعه": 4, "اربع": 4,
    "خمسه": 5, "خمس": 5,
    "سته": 6, "ست": 6,
    "سبعه": 7, "سبع": 7,
    "ثمانيه": 8, "ثمان": 8, "تمانيه": 8, "تمان": 8,
    "تسعه": 9, "تسع": 9,
}
_AR_TEENS: dict[str, int] = {
    "عشره": 10, "عشر": 10,
    "حداشر": 11, "اتناشر": 12, "تلتاشر": 13, "اربعتاشر": 14, "خمستاشر": 15,
    "ستاشر": 16, "سبعتاشر": 17, "تمنتاشر": 18, "تسعتاشر": 19,
}
_AR_TENS: dict[str, int] = {
    "عشرون": 20, "عشرين": 20,
    "ثلاثون": 30, "ثلاثين": 30, "تلاتين": 30,
    "اربعون": 40, "اربعين": 40,
    "خمسون": 50, "خمسين": 50,
    "ستون": 60, "ستين": 60,
    "سبعون": 70, "سبعين": 70,
    "ثمانون": 80, "ثمانين": 80, "تمانين": 80,
    "تسعون": 90, "تسعين": 90,
}
_AR_HUNDREDS: dict[str, int] = {
    "ميه": 100, "مئه": 100, "مايه": 100, "مائه": 100,
    "ميتين": 200, "مايتين": 200, "مئتين": 200, "مئتان": 200, "مائتين": 200, "مائتان": 200,
    "ثلاثميه": 300, "ثلاثمئه": 300, "ثلاثمايه": 300, "ثلاثمائه": 300, "تلتميه": 300,
    "اربعميه": 400, "اربعمئه": 400, "اربعمايه": 400, "اربعمائه": 400,
    "خمسميه": 500, "خمسمئه": 500, "خمسمايه": 500, "خمسمائه": 500,
    "ستميه": 600, "ستمئه": 600, "ستمايه": 600, "ستمائه": 600,
    "سبعميه": 700, "سبعمئه": 700, "سبعمايه": 700, "سبعمائه": 700,
    "ثمانميه": 800, "ثمانمئه": 800, "ثمانمايه": 800, "ثمانمائه": 800, "تمنميه": 800,
    "تسعميه": 900, "تسعمئه": 900, "تسعمايه": 900, "تسعمائه": 900,
}
# Remember ئ -> ي after _AR_WORD_TRANS, so normalize keys accordingly.
_AR_HUNDREDS = {
    "".join(_AR_WORD_TRANS.get(ch, ch) for ch in k): v for k, v in _AR_HUNDREDS.items()
}
_AR_EXACT_SCALES: dict[str, int] = {
    "الف": 1_000, "الفين": 2_000, "الفان": 2_000,
    "مليون": 1_000_000, "مليونين": 2_000_000, "مليونان": 2_000_000,
    "مليار": 1_000_000_000, "مليارين": 2_000_000_000, "ملياران": 2_000_000_000,
}
_AR_MULT_SCALES: dict[str, int] = {
    "الاف": 1_000, "تلاف": 1_000, "ملايين": 1_000_000, "مليارات": 1_000_000_000,
}
_AR_BARE_AMBIGUOUS = frozenset({"واحد", "واحده", "احد", "احدي", "ست"})
_AR_PREPOSITIONS = frozenset({"ل", "ب", "و", "ف", "ك"})
_AR_FRACTIONS: dict[str, Decimal] = {"ربع": Decimal("0.25"), "نص": Decimal("0.5"), "نصف": Decimal("0.5")}

_EN_UNITS: dict[str, int] = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4,
    "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
}
_EN_TEENS: dict[str, int] = {
    "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
}
_EN_TENS: dict[str, int] = {
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}
_EN_SCALES: dict[str, int] = {
    "hundred": 100, "thousand": 1_000, "million": 1_000_000, "billion": 1_000_000_000,
}
_EN_BARE_AMBIGUOUS = frozenset({"zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"})
_EN_TIME_UNIT_AFTER_RE = re.compile(r"^\s*(?:days?|weeks?|months?|years?|hours?|minutes?|seconds?)\b", re.I)
_EN_FRACTIONS: dict[str, Decimal] = {"half": Decimal("0.5"), "quarter": Decimal("0.25")}
_WORD_TOK_RE = re.compile(r"[A-Za-z]+|[\u0621-\u064a\u064b-\u065f\u0670\u0671\u06cc\u06a9]+")
_DIGIT_SCALE_WORD_AR_RE = re.compile(
    r"^\s+(ميه|مايه|الف|الاف|تلاف|مليون|ملايين|مليار|مليارات)(?![A-Za-z0-9_\u0621-\u064a\u0660-\u0669\u06f0-\u06f9])"
)
_DIGIT_SCALE_WORD_EN_RE = re.compile(r"^\s+(hundred|thousand|million|billion)\b", re.I)
_AR_TRAILING_W_DIGIT_RE = re.compile(r"^\s+و\s*([\d\u0660-\u0669\u06f0-\u06f9]+(?:\.\d+)?)")

# Metric cue patterns (key -> regex terms covering EN & AR business vocabulary).
# Specific constraint cues (min_budget, max_budget, pin_budget) precede generic "budget".
_METRIC_CUES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("profit", re.compile(r"\bprofit(?:_week|_prev|_net)?\b|\bloss(?:es)?\b|الربح|ربح|أرباح|ارباح|(?:ال)?خسارة|(?:ال)?خساره|(?:ال)?خسائر", re.I)),
    ("roas", re.compile(r"\broas\b|العائد(?:\s+الإعلاني)?|عائد\s+إعلاني", re.I)),
    ("reject_rate", re.compile(r"\breject(?:ion|ed)?(?:_rate)?\b|\brefus(?:al|ed)(?:_rate)?\b|الرفض|رفض|مرفوض(?:ة|ه)?", re.I)),
    ("return_rate", re.compile(r"\breturn(?:s|ed)?(?:_rate)?\b|المرتجع(?:ات)?|مرتجع(?:ات)?", re.I)),
    ("cash", re.compile(r"\bcash(?:_available|_collected|_floor)?\b|\bdeficit\b|الكاش|كاش|النقد|نقد|عجز", re.I)),
    ("min_budget", re.compile(r"\bmin(?:imum)?[_\s]+budget(?:[_\s]+per[_\s]+adset)?\b|الحد\s+الأدنى(?:\s+للميزانية|\s+للصرف)?|حد\s+أدنى(?:\s+للميزانية|\s+للصرف)?|أقل\s+ميزانية|اقل\s+ميزانية", re.I)),
    ("max_budget", re.compile(r"\bmax(?:imum)?[_\s]+budget(?:[_\s]+per[_\s]+adset)?\b|الحد\s+الأقصى(?:\s+للميزانية|\s+للصرف)?|حد\s+أقصى(?:\s+للميزانية|\s+للصرف)?|أقصى\s+ميزانية|اقصى\s+ميزانية|سقف\s+(?:الميزانية|الصرف)", re.I)),
    ("pin_budget", re.compile(r"\bpin(?:ned)?\b|ثبّ?ت|تثبيت|مثبّ?ت", re.I)),
    ("budget", re.compile(r"\bbudget(?:_weekly)?\b|الميزانية|ميزانية|الميزانيه|ميزانيه", re.I)),
    ("spend", re.compile(r"\bspend(?:_last_week)?\b|الصرف|صرف|الإنفاق|إنفاق|انفاق", re.I)),
    ("revenue", re.compile(r"\brevenue\b|\bsales\b|الإيراد(?:ات)?|إيراد(?:ات)?|المبيعات|مبيعات", re.I)),
    ("orders", re.compile(r"\borders?\b|الطلبات|طلبات|الأوردرات|أوردرات|اوردرات", re.I)),
    ("delivered", re.compile(r"\bdelivered\b|المسلّ?م|تسليم|تم\s+تسليم", re.I)),
    ("discount", re.compile(r"\bdiscount\b|الخصم|خصم|التخفيض|تخفيض", re.I)),
    ("change_pct", re.compile(r"\bchange(?:_pct)?\b|التغيير|تغيير|تعديل|نسبة\s+التغيير", re.I)),
    ("price", re.compile(r"\bprice\b|السعر|سعر", re.I)),
    ("cost", re.compile(r"\b(?:unit_|ship_|refusal_)?cost\b|\bcpa\b|التكلفة|تكلفة|تكلفه", re.I)),
    ("margin", re.compile(r"\bmargin\b|الهامش|هامش", re.I)),
    ("stock", re.compile(r"\b(?:stock|inventory|sizes?)\b|المخزون|مخزون|المقاسات|مقاسات", re.I)),
)

_LOSS_CUE_RE = re.compile(r"\bloss(?:es)?\b|\bdeficit\b|(?:ال)?(?:خسارة|خساره|خسائر|عجز)", re.I)
_NEGATED_LOSS_RE = re.compile(
    r"(?:\b(?:no|not|without|zero|avoid(?:ed|ing)?|prevent(?:ed|ing)?)\s+(?:a\s+|the\s+|any\s+)?(?:loss(?:es)?|deficit)\b"
    r"|(?:بدون|دون|بلا|لا\s+توجد|لا\s+يوجد|عدم\s+وجود|[نتيأا]?تجنب|تجنبنا|[نتيأا]?تفادى|تفادي|[نتيأا]?منع|منعنا|صفر)\s+(?:أي\s+|اي\s+)?(?:ال)?(?:خسارة|خساره|خسائر|عجز))",
    re.I,
)
_DOUBLE_NEGATION_BEFORE_RE = re.compile(
    r"(?:\b(?:did\s+not|didn['’]t|do\s+not|don['’]t|does\s+not|doesn['’]t|not|cannot|can['’]t|could\s+not|couldn['’]t|never|failed\s+to|unable\s+to)"
    r"|لم|لن|لا|ما|غير|مش|فشل(?:نا|وا)?\s+في|لم\s+نتمكن\s+من|تعذر)\s*$",
    re.I,
)
_SIZE_CONTEXT_RE = re.compile(
    r"\b(?:sizes?|apparel|garments?|shirts?|hoodies?|jeans|dresses?|pcs?|pieces?|units?)\b"
    r"|مقاس|مقاسات|قياس|قطعة|قطعه|قطع|متبقي|مخزون",
    re.I,
)
_BUSINESS_SCALE_CONTEXT_RE = re.compile(
    r"\b(?:made|earned?|generat(?:e|ed|ing)|total(?:ed|led)?|reach(?:ed|ing)?|hit|worth|value(?:d)?\s+at|gross(?:ed)?|net(?:ted)?)\b"
    r"|حقق(?:نا|ت)?|بلغ(?:ت)?|وصل(?:ت)?|جنيه|جنية|دولار|egp|usd",
    re.I,
)
_TRAILING_SIZE_TOKEN_RE = re.compile(r"^\s*(?:و|and|,|/)?\s*(?:XS|S|L|XL|XXL|XXXL)(?!\w)", re.I)
_FINANCIAL_METRICS = frozenset({"profit", "budget", "min_budget", "max_budget", "pin_budget", "spend", "revenue", "cash", "cost", "margin", "price"})

# Cost/fee checked before refusal/reject so refusal_cost maps to "cost", not "reject_rate".
# Specific budget constraint fields checked before generic "budget".
_FIELD_METRIC_RULES: tuple[tuple[str, str], ...] = (
    ("cost", "cost"),
    ("cpa", "cost"),
    ("ratio", "ratio"),
    ("min_budget", "min_budget"),
    ("max_budget", "max_budget"),
    ("pinned", "pin_budget"),
    ("profit", "profit"),
    ("roas", "roas"),
    ("reject", "reject_rate"),
    ("refus", "reject_rate"),
    ("return", "return_rate"),
    ("cash", "cash"),
    ("budget", "budget"),
    ("spend", "spend"),
    ("revenue", "revenue"),
    ("sales", "revenue"),
    ("order", "orders"),
    ("deliver", "delivered"),
    ("discount", "discount"),
    ("change_pct", "change_pct"),
    ("price", "price"),
    ("margin", "margin"),
    ("stock", "stock"),
    ("inventory", "stock"),
)

_PERCENT_FIELD_HINTS = ("rate", "pct", "percent", "ratio", "discount", "fee_rate", "coverage")
_CURRENCY_FIELD_HINTS = (
    "profit", "spend", "budget", "cash", "revenue", "sales",
    "price", "cost", "cpa", "margin", "stale_value", "egp",
)
_COUNT_FIELD_HINTS = ("orders", "delivered", "refused", "returned", "impressions", "clicks", "units", "qty")

# Patterns to ignore before extracting numeric tokens (ISO/slash dates, timestamps, UUIDs, model tags).
_SKIP_SPAN_RE = re.compile(
    r"\b\d{4}-\d{2}-\d{2}(?:[T\s]\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)?\b"
    r"|\b\d{4}/\d{1,2}/\d{1,2}\b"
    r"|\b\d{1,2}/\d{1,2}/\d{4}\b"
    r"|\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
    r"|\b(?:fake|gemini|gpt|deepseek|ollama|claude)/[A-Za-z0-9._-]+\b",
    re.IGNORECASE,
)

_CURRENCY_PREFIX_RE = re.compile(r"(?:EGP|USD|LE|L\.E\.?|ج\.?م\.?|جنيه|جنية|\$)\s*$", re.IGNORECASE)
_CURRENCY_SUFFIX_RE = re.compile(r"^\s*(?:EGP|USD|LE|L\.E\.?|ج\.?م\.?|جنيه|جنية|\$)", re.IGNORECASE)

# Core numeric atom: supports thousands commas, decimals, and leading-dot decimals (.5, .354).
_NUM_ATOM = r"(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)"
_SCI_SUFFIX = r"(?:[eE][+-]?\d+)?"
_SCALE_SUFFIX = r"(?:\s*[kKmMbB](?!\w))?"

_RANGE_RE = re.compile(
    rf"(?P<lo>[+-]?{_NUM_ATOM}{_SCI_SUFFIX}{_SCALE_SUFFIX})"
    rf"(?:\s*%)?"
    rf"\s*(?P<sep>[-–—]|to|إلى|الى)\s*"
    rf"(?P<hi>[+-]?{_NUM_ATOM}{_SCI_SUFFIX}{_SCALE_SUFFIX})"
    rf"(?P<pct>\s*%)?",
    re.IGNORECASE,
)

_SINGLE_NUM_RE = re.compile(
    rf"(?P<sign>[+-])?(?P<core>{_NUM_ATOM})(?P<sci>[eE][+-]?\d+)?(?P<scale>\s*[kKmMbB](?!\w))?(?P<pct>\s*%)?"
)

_SCALE_MULT = {"k": Decimal("1000"), "m": Decimal("1000000"), "b": Decimal("1000000000")}
_ID_TOKEN_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*\d+$")
_SHORT_CODE_TOKENS = frozenset({"d0", "s0", "s1", "s2", "h1", "h2", "h3", "h4", "a2", "v1", "v2"})
_MODEL_TOKEN_RE = re.compile(r"^(?:gpt|qwen|llama|gemini|claude|deepseek|mistral)[-a-z0-9.]*$", re.I)
_DATE_STR_RE = re.compile(
    r"^(?:\d{4}-\d{2}-\d{2}(?:[T\s]\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)?|\d{4}/\d{1,2}/\d{1,2}|\d{1,2}/\d{1,2}/\d{4})$"
)
_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
_CLAUSE_DELIMS = (".", "،", ",", ";", "؛", "\n", " and ", " و ", " while ", " بينما ")
_SUMMARY_KEYS = frozenset({"profit_week", "profit_prev", "reject_rate", "spend", "roas", "cash_collected"})


@dataclass(frozen=True)
class EvidenceEntry:
    raw: Any
    value: Decimal
    source: str
    field_path: str
    metric: str | None = None
    kind: str = "number"


@dataclass
class EvidenceIndex:
    entries: list[EvidenceEntry] = field(default_factory=list)
    known_ids: set[str] = field(default_factory=set)
    strict_context: bool = True

    def values_as_strings(self) -> set[str]:
        out: set[str] = set()
        for e in self.entries:
            key = _format_decimal_key(e.value)
            if key is not None:
                out.add(key)
            if isinstance(e.raw, (int, float)) and not isinstance(e.raw, bool) and math.isfinite(e.raw):
                out.add(str(e.raw))
                out.add(f"{e.raw:.2f}".rstrip("0").rstrip("."))
        return out

    @classmethod
    def from_allowed_set(cls, allowed: set[str]) -> EvidenceIndex:
        entries: list[EvidenceEntry] = []
        for raw in allowed:
            dec = _parse_decimal(str(raw))
            if dec is None:
                continue
            entries.append(EvidenceEntry(raw=raw, value=dec, source="legacy_allowlist", field_path="", metric=None, kind="number"))
        return cls(entries=entries, strict_context=False)


@dataclass(frozen=True)
class NumericClaim:
    start: int
    end: int
    raw_text: str
    value: Decimal | None
    is_range: bool = False
    range_high: Decimal | None = None
    is_percent: bool = False
    is_currency: bool = False
    is_loss: bool = False
    overflow: bool = False
    ambiguous_scale: bool = False
    inferred_metric: str | None = None
    raw_core: str = ""


@dataclass(frozen=True)
class ClaimVerification:
    claim: NumericClaim
    status: str  # "grounded" | "unsupported" | "ambiguous" | "metric_mismatch" | "sign_mismatch"
    match_type: str | None = None
    matched_sources: tuple[str, ...] = ()
    matched_fields: tuple[str, ...] = ()
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "raw": self.claim.raw_text,
            "value": str(self.claim.value) if self.claim.value is not None else None,
            "status": self.status,
            "metric": self.claim.inferred_metric,
            "is_percent": self.claim.is_percent,
            "is_currency": self.claim.is_currency,
            "match_type": self.match_type,
            "sources": list(self.matched_sources),
            "fields": list(self.matched_fields),
        }
        if self.claim.is_loss:
            d["is_loss"] = True
        if self.claim.is_range:
            d["range_high"] = str(self.claim.range_high) if self.claim.range_high is not None else None
        if self.reason:
            d["reason"] = self.reason
        return d


@dataclass
class GroundingReport:
    cleaned_text: str = ""
    flags: list[str] = field(default_factory=list)
    ambiguous_flags: list[str] = field(default_factory=list)
    dropped_constraints: list[dict[str, Any]] = field(default_factory=list)
    claims: list[ClaimVerification] = field(default_factory=list)

    @property
    def all_grounded(self) -> bool:
        return all(c.status == "grounded" for c in self.claims)

    def summary(self) -> dict[str, Any]:
        counts = {
            "grounded": 0,
            "unsupported": 0,
            "ambiguous": 0,
            "metric_mismatch": 0,
            "sign_mismatch": 0,
            "unknown_identifier": 0,
        }
        for c in self.claims:
            counts[c.status] = counts.get(c.status, 0) + 1
        return {
            "total_claims": len(self.claims),
            "counts": counts,
            "flags": list(self.flags),
            "ambiguous_flags": list(self.ambiguous_flags),
            "dropped_constraints": list(self.dropped_constraints),
            "claims": [c.to_dict() for c in self.claims],
        }


def _normalize_digits(text: str) -> str:
    return text.translate(_NORMALIZE_TABLE)


def _format_decimal_key(val: Decimal) -> str | None:
    try:
        if not val.is_finite() or abs(val.adjusted()) > _MAX_ABS_EXPONENT:
            return None
        norm = val.normalize()
        s = format(norm, "f")
    except (InvalidOperation, Overflow, ValueError):
        return None
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def _parse_decimal(raw: str, sci: str = "", scale: str = "") -> Decimal | None:
    cleaned = raw.replace(",", "").strip()
    if not cleaned:
        return None
    sci_clean = sci.strip()
    if sci_clean:
        exp_match = re.fullmatch(r"[eE]([+-]?\d+)", sci_clean)
        if not exp_match:
            return None
        try:
            exp_val = int(exp_match.group(1))
        except ValueError:
            return None
        if abs(exp_val) > _MAX_ABS_EXPONENT:
            return None
    try:
        dec = Decimal(f"{cleaned}{sci_clean}")
        if not dec.is_finite():
            return None
        if dec != Decimal("0") and abs(dec.adjusted()) > _MAX_ABS_EXPONENT:
            return None
        scale_clean = scale.strip().lower()
        if scale_clean:
            mult = _SCALE_MULT.get(scale_clean)
            if mult is not None:
                dec = dec * mult
        if not dec.is_finite() or (dec != Decimal("0") and abs(dec.adjusted()) > _MAX_ABS_EXPONENT):
            return None
        return dec
    except (InvalidOperation, Overflow, ValueError):
        return None


def _safe_negate(val: Decimal) -> Decimal | None:
    try:
        res = -val
        return res if res.is_finite() else None
    except (InvalidOperation, Overflow):
        return None


def _infer_metric_from_field(field_name: str) -> str | None:
    low = field_name.lower()
    # Compound ratio fields combining 2+ distinct metrics (e.g. profit_orders_ratio) -> "ratio".
    if "ratio" in low:
        return "ratio"
    for needle, metric in _FIELD_METRIC_RULES:
        if needle in low:
            return metric
    return None


def _infer_kind_from_field(field_name: str, value: Decimal) -> str:
    low = field_name.lower()
    if any(h in low for h in _PERCENT_FIELD_HINTS):
        return "percent"
    if any(h in low for h in _CURRENCY_FIELD_HINTS):
        return "currency"
    if "roas" in low:
        return "ratio"
    if any(h in low for h in _COUNT_FIELD_HINTS):
        return "count"
    if Decimal("-1") <= value <= Decimal("1") and value != value.to_integral_value():
        return "ratio"
    return "number"


def _is_metadata_string(value: str) -> bool:
    s = value.strip()
    return (not s) or bool(_DATE_STR_RE.match(s) or _UUID_RE.match(s))


def _enclosing_token(norm_text: str, start: int, end: int) -> str:
    ls = start
    while ls > 0 and (norm_text[ls - 1].isalnum() or norm_text[ls - 1] in "_-"):
        ls -= 1
    le = end
    while le < len(norm_text) and (norm_text[le].isalnum() or norm_text[le] in "_-"):
        le += 1
    return norm_text[ls:le]


def _add_structured_evidence(
    index: EvidenceIndex,
    obj: Any,
    source: str,
    path: str = "",
    field_name: str = "",
) -> None:
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            key = str(k)
            cp = f"{path}.{key}" if path else key
            if key in _IDENTIFIER_SKIP_KEYS:
                if isinstance(v, str) and v.strip():
                    index.known_ids.add(v.strip())
                continue
            _add_structured_evidence(index, v, source, cp, key)
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            _add_structured_evidence(index, item, source, f"{path}[{i}]", field_name)
    elif isinstance(obj, (int, float)):
        if not math.isfinite(obj):
            return
        dec = _parse_decimal(str(obj))
        if dec is None:
            return
        index.entries.append(
            EvidenceEntry(
                raw=obj,
                value=dec,
                source=source,
                field_path=path or field_name,
                metric=_infer_metric_from_field(field_name),
                kind=_infer_kind_from_field(field_name, dec),
            )
        )
    elif isinstance(obj, str):
        stripped = obj.strip()
        if not stripped:
            return
        if _is_metadata_string(stripped):
            index.known_ids.add(stripped)
            return
        if _ID_TOKEN_RE.match(stripped) or field_name in _METADATA_KEYS:
            if _ID_TOKEN_RE.match(stripped):
                index.known_ids.add(stripped)
            if field_name in _METADATA_KEYS:
                return
        norm = _normalize_digits(stripped)
        m = _SINGLE_NUM_RE.fullmatch(norm)
        if m:
            raw_num = (m.group("sign") or "") + m.group("core")
            dec = _parse_decimal(raw_num, m.group("sci") or "", m.group("scale") or "")
            if dec is not None:
                pct = bool(m.group("pct"))
                index.entries.append(
                    EvidenceEntry(
                        raw=obj,
                        value=dec,
                        source=source,
                        field_path=path or field_name,
                        metric=_infer_metric_from_field(field_name),
                        kind="percent" if pct else _infer_kind_from_field(field_name, dec),
                    )
                )


def _extract_user_message_known_ids(message: str) -> set[str]:
    """Extract explicit non-metric identifier tokens (e.g. adset_9, g1, p1) from user input."""
    ids: set[str] = set()
    for m in re.finditer(r"\b[A-Za-z][A-Za-z0-9_-]*\d+\b", message):
        tok = m.group(0)
        low = tok.lower()
        if any(low.startswith(f"{pfx}_") or low.startswith(f"{pfx}-") for pfx in _METRIC_ID_PREFIXES):
            continue
        if _ID_TOKEN_RE.match(tok):
            ids.add(tok)
    return ids


def _add_user_message_evidence(index: EvidenceIndex, message: str) -> None:
    if not message or not message.strip():
        return
    index.known_ids.update(_extract_user_message_known_ids(message))
    for c in extract_numeric_claims(message, known_ids=index.known_ids):
        if c.overflow or c.value is None:
            continue
        kind = "percent" if c.is_percent else ("currency" if c.is_currency else "number")
        index.entries.append(
            EvidenceEntry(raw=c.raw_text, value=c.value, source="user:message", field_path="message", metric=c.inferred_metric, kind=kind)
        )
        if c.is_range and c.range_high is not None:
            index.entries.append(
                EvidenceEntry(raw=c.raw_text, value=c.range_high, source="user:message", field_path="message", metric=c.inferred_metric, kind=kind)
            )


def build_evidence_index(
    tool_results: list[dict[str, Any]] | None = None,
    *,
    state_summary: dict[str, Any] | None = None,
    user_message: str | None = None,
    extra_sources: dict[str, Any] | None = None,
    strict_context: bool = True,
) -> EvidenceIndex:
    """Build a traceable EvidenceIndex from tool outputs, state summary, and user message."""
    index = EvidenceIndex(strict_context=strict_context)

    if state_summary is not None:
        _add_structured_evidence(index, state_summary, source="state:summary")

    for i, tr in enumerate(tool_results or []):
        if not isinstance(tr, dict):
            _add_structured_evidence(index, tr, source=f"tool:result_{i}")
            continue
        if len(tr) == 1:
            only_key, only_val = next(iter(tr.items()))
            if isinstance(only_val, (dict, list)):
                _add_structured_evidence(index, only_val, source=f"tool:{only_key}")
                continue
        src = "tool:metrics_summary" if (i == 0 and any(k in tr for k in _SUMMARY_KEYS)) else f"tool:result_{i}"
        _add_structured_evidence(index, tr, source=src)

    if extra_sources:
        for name, payload in extra_sources.items():
            _add_structured_evidence(index, payload, source=name)

    if user_message:
        _add_user_message_evidence(index, user_message)

    return index


def collect_allowed_numbers(tool_results: list[dict[str, Any]]) -> set[str]:
    """Backwards-compatible flat allow-set built via the clean EvidenceIndex."""
    return build_evidence_index(tool_results=tool_results).values_as_strings()


def _clause_slice_left(norm_text: str, start: int, window: int = 32) -> str:
    chunk = norm_text[max(0, start - window) : start]
    for delim in _CLAUSE_DELIMS:
        pos = chunk.rfind(delim)
        if pos >= 0:
            chunk = chunk[pos + len(delim) :]
    return chunk


def _clause_slice_right(norm_text: str, end: int, window: int = 24) -> str:
    chunk = norm_text[end : min(len(norm_text), end + window)]
    for delim in _CLAUSE_DELIMS:
        pos = chunk.find(delim)
        if pos >= 0:
            chunk = chunk[:pos]
    return chunk


def _infer_claim_metric(norm_text: str, start: int, end: int) -> str | None:
    # Prefer the closest cue; break ties by longer matched span so
    # "الحد الأدنى للميزانية" beats its nested substring "الميزانية".
    left_raw = _clause_slice_left(norm_text, start, window=48)
    best_left: tuple[int, int, str] | None = None
    for metric, pat in _METRIC_CUES:
        for m in pat.finditer(left_raw):
            dist = len(left_raw) - m.end()
            cand = (dist, -(m.end() - m.start()), metric)
            if best_left is None or cand < best_left:
                best_left = cand
    if best_left is not None and best_left[0] <= 24:
        return best_left[2]

    right_raw = _clause_slice_right(norm_text, end)
    best_right: tuple[int, int, str] | None = None
    for metric, pat in _METRIC_CUES:
        m = pat.search(right_raw)
        if m:
            cand = (m.start(), -(m.end() - m.start()), metric)
            if best_right is None or cand < best_right:
                best_right = cand
    if best_right is not None and best_right[0] <= 18:
        return best_right[2]
    return None


def _has_loss_cue(norm_text: str, start: int) -> bool:
    left_raw = _clause_slice_left(norm_text, start, window=64)
    # Only treat a negated-loss span as truly negated when NOT preceded by a double negator
    # (e.g. "لم نتجنب خسارة 500" / "did not avoid loss of 500" = actual loss).
    negated_spans: list[tuple[int, int]] = []
    for nm in _NEGATED_LOSS_RE.finditer(left_raw):
        prefix = left_raw[: nm.start()]
        if _DOUBLE_NEGATION_BEFORE_RE.search(prefix):
            continue
        negated_spans.append((nm.start(), nm.end()))
    last_active: re.Match[str] | None = None
    for hit in _LOSS_CUE_RE.finditer(left_raw):
        if _overlaps((hit.start(), hit.end()), negated_spans):
            continue
        last_active = hit
    return last_active is not None and (len(left_raw) - last_active.end()) <= 48


def _classify_spaced_m_suffix(
    norm_text: str,
    start: int,
    end: int,
    scale_raw: str,
    inferred_metric: str | None,
) -> str:
    """Classify a trailing 'M'/'m' suffix as 'scale', 'size', or 'ambiguous'."""
    if not scale_raw or scale_raw.strip().lower() != "m":
        return "scale"
    # Directly attached (e.g. "2M", "1.5m") is always million scale.
    if scale_raw == scale_raw.lstrip():
        return "scale"
    # Currency immediately following (e.g. "1.5 M EGP", "2 M جنيه") confirms million scale.
    if _CURRENCY_SUFFIX_RE.match(norm_text[end : min(len(norm_text), end + 12)]):
        return "scale"
    if _TRAILING_SIZE_TOKEN_RE.match(norm_text[end : min(len(norm_text), end + 12)]):
        return "size"
    left_raw = _clause_slice_left(norm_text, start, window=32)
    right_raw = _clause_slice_right(norm_text, end, window=24)
    # Inspect a wider sentence prefix when the local clause after "and" / "و" is empty
    # (e.g. "Size 10 M and 10 m remaining.").
    sentence_left = norm_text[max(0, start - 32) : start]
    for delim in (".", ";", "؛", "\n"):
        pos = sentence_left.rfind(delim)
        if pos >= 0:
            sentence_left = sentence_left[pos + 1 :]
    if inferred_metric == "stock" or _SIZE_CONTEXT_RE.search(left_raw) or _SIZE_CONTEXT_RE.search(right_raw):
        return "size"
    if not left_raw.strip() and _SIZE_CONTEXT_RE.search(sentence_left):
        return "size"
    if inferred_metric in _FINANCIAL_METRICS or _BUSINESS_SCALE_CONTEXT_RE.search(left_raw):
        return "scale"
    return "ambiguous"


def _overlaps(span: tuple[int, int], used: list[tuple[int, int]]) -> bool:
    s, e = span
    return any(s < ue and e > us for us, ue in used)


def _is_skipped_identifier(norm_text: str, start: int, end: int, match: re.Match[str], known_ids: set[str]) -> bool:
    token = _enclosing_token(norm_text, start, end)
    if known_ids and token in known_ids:
        return True
    # Never skip scientific notation, scale suffixes, percentages, or currency amounts.
    if match.group("sci") or match.group("scale") or match.group("pct"):
        return False
    if _CURRENCY_PREFIX_RE.search(norm_text[max(0, start - 10) : start]):
        return False
    if _CURRENCY_SUFFIX_RE.match(norm_text[end : min(len(norm_text), end + 12)]):
        return False
    low = token.lower()
    return low in _SHORT_CODE_TOKENS or bool(_MODEL_TOKEN_RE.match(low))


def _is_binary_subtraction_minus(norm_text: str, sign_pos: int) -> bool:
    if sign_pos <= 0:
        return False
    prev = norm_text[sign_pos - 1]
    return prev.isdigit() or prev in ")]"


def _parse_range_endpoint(raw: str) -> tuple[Decimal | None, bool, bool]:
    stripped = raw.strip()
    pct = stripped.endswith("%")
    token = stripped.rstrip("%").strip()
    m = _SINGLE_NUM_RE.fullmatch(token)
    if not m:
        return None, pct, False
    num_str = (m.group("sign") or "") + m.group("core")
    dec = _parse_decimal(num_str, m.group("sci") or "", m.group("scale") or "")
    overflow = dec is None
    return dec, pct, overflow


def _norm_ar_word(word: str) -> str:
    out: list[str] = []
    for ch in word:
        if ch in _AR_WORD_STRIP_CHARS:
            continue
        out.append(_AR_WORD_TRANS.get(ch, ch))
    return "".join(out)


def _match_word_pct_suffix(text: str, end: int) -> tuple[int, bool]:
    """Extend *end* if immediately followed by a word-based percentage suffix."""
    tail = text[end : min(len(text), end + 32)]
    # Normalize Arabic letters/diacritics for suffix check while mapping end back accurately.
    ar_chars: list[str] = []
    ar_ends: list[int] = []
    for idx, ch in enumerate(tail):
        if ch in _AR_WORD_STRIP_CHARS:
            continue
        ar_chars.append(_AR_WORD_TRANS.get(ch, ch))
        ar_ends.append(end + idx + 1)
    ar_norm = "".join(ar_chars)
    m_ar = _WORD_PCT_SUFFIX_AR_RE.match(ar_norm)
    if m_ar:
        return ar_ends[m_ar.end() - 1], True
    m_en = _WORD_PCT_SUFFIX_EN_RE.match(tail)
    if m_en:
        return end + m_en.end(), True
    return end, False


def _is_ar_num_word(tok: str) -> bool:
    return (
        tok in _AR_UNITS
        or tok in _AR_TEENS
        or tok in _AR_TENS
        or tok in _AR_HUNDREDS
        or tok in _AR_EXACT_SCALES
        or tok in _AR_MULT_SCALES
    )


def _is_en_num_word(tok: str) -> bool:
    return tok in _EN_UNITS or tok in _EN_TEENS or tok in _EN_TENS or tok in _EN_SCALES


def _norm_ar_with_offsets(raw: str, base_offset: int) -> tuple[str, list[int]]:
    """Normalize Arabic letters/diacritics while tracking original start offsets."""
    chars: list[str] = []
    starts: list[int] = []
    for idx, ch in enumerate(raw):
        if ch in _AR_WORD_STRIP_CHARS:
            continue
        chars.append(_AR_WORD_TRANS.get(ch, ch))
        starts.append(base_offset + idx)
    return "".join(chars), starts


def _is_valid_ar_word_seq(tokens: list[str]) -> bool:
    """Reject non-monotonic or invalid Arabic word-number sequences (e.g. 'خمسة سبعة', 'ألف ألف')."""
    if not tokens:
        return False
    prev_kind = "start"
    last_major_scale = float("inf")
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok in ("احد", "احدي", "اثنا", "اثني") and i + 1 < len(tokens) and tokens[i + 1] == "عشر":
            if prev_kind not in ("start", "scale", "hundred"):
                return False
            prev_kind = "teen"
            i += 2
            continue
        if tok in _AR_UNITS and 3 <= _AR_UNITS[tok] <= 9 and i + 1 < len(tokens) and tokens[i + 1] in ("ميه", "مايه"):
            if prev_kind not in ("start", "scale"):
                return False
            prev_kind = "hundred"
            i += 2
            continue
        if tok in _AR_UNITS and 3 <= _AR_UNITS[tok] <= 9 and i + 1 < len(tokens) and tokens[i + 1] in ("عشر", "عشره"):
            if prev_kind not in ("start", "scale", "hundred"):
                return False
            prev_kind = "teen"
            i += 2
            continue
        if tok in _AR_UNITS:
            # Arabic places units before tens with "و" ("خمسة وعشرين"), never unit->unit ("خمسة سبعة").
            if prev_kind not in ("start", "scale", "hundred"):
                return False
            prev_kind = "zero" if _AR_UNITS[tok] == 0 else "unit"
        elif tok in _AR_TEENS:
            if prev_kind not in ("start", "scale", "hundred"):
                return False
            prev_kind = "teen"
        elif tok in _AR_TENS:
            # Arabic allows "خمسة وعشرين" (unit -> ten), never ten->ten ("عشرين ثلاثين") or teen->ten.
            if prev_kind not in ("start", "scale", "hundred", "unit"):
                return False
            prev_kind = "ten"
        elif tok in _AR_HUNDREDS:
            if prev_kind not in ("start", "scale"):
                return False
            prev_kind = "hundred"
        elif tok in _AR_EXACT_SCALES:
            scale = _AR_EXACT_SCALES[tok]
            if scale >= last_major_scale:
                return False
            if prev_kind == "zero":
                return False
            if tok in ("الفين", "الفان", "مليونين", "مليونان", "مليارين", "ملياران") and prev_kind not in ("start", "scale"):
                return False
            last_major_scale = scale
            prev_kind = "scale"
        elif tok in _AR_MULT_SCALES:
            scale = _AR_MULT_SCALES[tok]
            if scale >= last_major_scale or prev_kind == "zero":
                return False
            last_major_scale = scale
            prev_kind = "scale"
        elif tok in ("نص", "نصف") and last_major_scale < float("inf") and prev_kind == "scale":
            prev_kind = "frac"
        else:
            return False
        i += 1
    return True


def _parse_ar_word_seq(tokens: list[str]) -> Decimal | None:
    if not _is_valid_ar_word_seq(tokens):
        return None
    total = 0
    current = 0
    saw_value = False
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok in ("احد", "احدي", "اثنا", "اثني") and i + 1 < len(tokens) and tokens[i + 1] == "عشر":
            current += 11 if tok in ("احد", "احدي") else 12
            saw_value = True
            i += 2
            continue
        if tok in _AR_UNITS and 3 <= _AR_UNITS[tok] <= 9 and i + 1 < len(tokens) and tokens[i + 1] in ("ميه", "مايه"):
            current += _AR_UNITS[tok] * 100
            saw_value = True
            i += 2
            continue
        if tok in _AR_UNITS:
            val = _AR_UNITS[tok]
            if 3 <= val <= 9 and i + 1 < len(tokens) and tokens[i + 1] in ("عشر", "عشره"):
                current += 10 + val
                saw_value = True
                i += 2
                continue
            current += val
            saw_value = True
        elif tok in _AR_TEENS:
            current += _AR_TEENS[tok]
            saw_value = True
        elif tok in _AR_TENS:
            current += _AR_TENS[tok]
            saw_value = True
        elif tok in _AR_HUNDREDS:
            current += _AR_HUNDREDS[tok]
            saw_value = True
        elif tok in _AR_EXACT_SCALES:
            exact = _AR_EXACT_SCALES[tok]
            if exact in (2_000, 2_000_000, 2_000_000_000):
                total += exact
            elif current > 0:
                total += current * exact
                current = 0
            else:
                total += exact
            saw_value = True
        elif tok in _AR_MULT_SCALES:
            mult = _AR_MULT_SCALES[tok]
            total += (current if current > 0 else 1) * mult
            current = 0
            saw_value = True
        elif tok in ("نص", "نصف") and total > 0:
            last_scale = 1_000_000_000 if total % 1_000_000_000 == 0 else (1_000_000 if total % 1_000_000 == 0 else 1_000)
            total += last_scale // 2
        else:
            return None
        i += 1
    return Decimal(total + current) if saw_value else None


def _is_valid_en_word_seq(tokens: list[str]) -> bool:
    """Reject non-monotonic or invalid English word-number sequences (e.g. 'two three', 'two million million')."""
    if not tokens:
        return False
    prev_kind = "start"
    last_major_scale = float("inf")
    for tok in tokens:
        if tok in _EN_UNITS:
            if _EN_UNITS[tok] == 0:
                if prev_kind != "start":
                    return False
                prev_kind = "zero"
            else:
                if prev_kind not in ("start", "ten", "hundred", "scale"):
                    return False
                prev_kind = "unit"
        elif tok in _EN_TEENS:
            if prev_kind not in ("start", "hundred", "scale"):
                return False
            prev_kind = "teen"
        elif tok in _EN_TENS:
            if prev_kind not in ("start", "hundred", "scale"):
                return False
            prev_kind = "ten"
        elif tok == "hundred":
            if prev_kind not in ("start", "unit", "scale"):
                return False
            prev_kind = "hundred"
        elif tok in ("thousand", "million", "billion"):
            scale = _EN_SCALES[tok]
            if scale >= last_major_scale or prev_kind == "zero":
                return False
            last_major_scale = scale
            prev_kind = "scale"
        else:
            return False
    return True


def _parse_en_word_seq(tokens: list[str]) -> Decimal | None:
    if not _is_valid_en_word_seq(tokens):
        return None
    total = 0
    current = 0
    saw_value = False
    for tok in tokens:
        if tok in _EN_UNITS:
            current += _EN_UNITS[tok]
            saw_value = True
        elif tok in _EN_TEENS:
            current += _EN_TEENS[tok]
            saw_value = True
        elif tok in _EN_TENS:
            current += _EN_TENS[tok]
            saw_value = True
        elif tok == "hundred":
            current = (current if current > 0 else 1) * 100
            saw_value = True
        elif tok in ("thousand", "million", "billion"):
            total += (current if current > 0 else 1) * _EN_SCALES[tok]
            current = 0
            saw_value = True
        else:
            return None
    return Decimal(total + current) if saw_value else None


def _match_digit_word_scale(text: str, end: int) -> tuple[int, Decimal | None]:
    """Match trailing Arabic/English word scale immediately after a digit token (e.g. '1.5 million', '2.5 ألف')."""
    tail = text[end : min(len(text), end + 24)]
    ar_norm, starts = _norm_ar_with_offsets(tail, end)
    m_ar = _DIGIT_SCALE_WORD_AR_RE.match(ar_norm)
    if m_ar:
        word = m_ar.group(1)
        scale_val = _AR_HUNDREDS.get(word) or _AR_EXACT_SCALES.get(word) or _AR_MULT_SCALES.get(word)
        if scale_val:
            end_pos = starts[m_ar.end(1) - 1] + 1
            return end_pos, Decimal(scale_val)
    m_en = _DIGIT_SCALE_WORD_EN_RE.match(tail)
    if m_en:
        scale_val = _EN_SCALES.get(m_en.group(1).lower())
        if scale_val:
            return end + m_en.end(1), Decimal(scale_val)
    return end, None


def _extract_word_numeric_claims(
    text: str,
    norm: str,
    used: list[tuple[int, int]],
) -> list[NumericClaim]:
    """Extract Arabic and English spelled-out numbers, fractions, and word percentages."""
    tokens = list(_WORD_TOK_RE.finditer(text))
    claims: list[NumericClaim] = []
    i = 0
    while i < len(tokens):
        m = tokens[i]
        if _overlaps((m.start(), m.end()), used):
            i += 1
            continue
        raw_tok = m.group(0)
        is_ar = "\u0600" <= raw_tok[0] <= "\u06ff"

        if is_ar:
            first_norm, first_starts = _norm_ar_with_offsets(raw_tok, m.start())
            claim_start = m.start()

            # Handle fractional Arabic scale prefix: "ربع مليون" -> 250000, "نص مليون" / "نصف مليون" -> 500000.
            if first_norm in _AR_FRACTIONS and i + 1 < len(tokens):
                gap = text[m.end() : tokens[i + 1].start()]
                nxt_norm = _norm_ar_word(tokens[i + 1].group(0))
                scale_val = _AR_EXACT_SCALES.get(nxt_norm)
                if gap and all(ch.isspace() for ch in gap) and scale_val:
                    span_end = tokens[i + 1].end()
                    val = (_AR_FRACTIONS[first_norm] * Decimal(scale_val)).normalize()
                    val = Decimal(int(val)) if val == val.to_integral_value() else val
                    full_end, is_pct = _match_word_pct_suffix(text, span_end)
                    is_curr = bool(
                        _CURRENCY_PREFIX_RE.search(norm[max(0, claim_start - 10) : claim_start])
                        or _CURRENCY_SUFFIX_RE.match(norm[full_end : min(len(norm), full_end + 12)])
                    )
                    if not _overlaps((claim_start, full_end), used):
                        inferred_metric = _infer_claim_metric(norm, claim_start, full_end)
                        is_loss = val > Decimal("0") and _has_loss_cue(norm, claim_start)
                        used.append((claim_start, full_end))
                        claims.append(
                            NumericClaim(
                                start=claim_start,
                                end=full_end,
                                raw_text=text[claim_start:full_end],
                                value=val,
                                is_percent=is_pct,
                                is_currency=is_curr,
                                is_loss=is_loss,
                                inferred_metric=inferred_metric,
                                raw_core=text[claim_start:span_end],
                            )
                        )
                    i += 2
                    continue

            # Handle attached Arabic prepositions (e.g. "لألفين", "بألفين", "لمليون", "بخمسمائة").
            if not _is_ar_num_word(first_norm):
                if (
                    len(first_norm) > 2
                    and first_norm[0] in _AR_PREPOSITIONS
                    and _is_ar_num_word(first_norm[1:])
                    and first_norm[1:] not in _AR_BARE_AMBIGUOUS
                ):
                    claim_start = first_starts[1]
                    first_norm = first_norm[1:]
                else:
                    i += 1
                    continue

            seq_words = [first_norm]
            j = i + 1
            span_end = m.end()
            while j < len(tokens):
                gap = text[tokens[j - 1].end() : tokens[j].start()]
                if not gap or not all(ch.isspace() for ch in gap):
                    break
                nxt_norm = _norm_ar_word(tokens[j].group(0))
                if nxt_norm == "و" and j + 1 < len(tokens):
                    gap2 = text[tokens[j].end() : tokens[j + 1].start()]
                    nxt2 = _norm_ar_word(tokens[j + 1].group(0))
                    if gap2 and all(ch.isspace() for ch in gap2) and (_is_ar_num_word(nxt2) or nxt2 in ("نص", "نصف")):
                        cand = seq_words + [nxt2]
                        if _is_valid_ar_word_seq(cand):
                            seq_words = cand
                            span_end = tokens[j + 1].end()
                            j += 2
                            continue
                    break
                if nxt_norm.startswith("و") and len(nxt_norm) > 1:
                    stripped = nxt_norm[1:]
                    if _is_ar_num_word(stripped) or stripped in ("نص", "نصف"):
                        cand = seq_words + [stripped]
                        if _is_valid_ar_word_seq(cand):
                            seq_words = cand
                            span_end = tokens[j].end()
                            j += 1
                            continue
                        break
                if _is_ar_num_word(nxt_norm):
                    cand = seq_words + [nxt_norm]
                    if _is_valid_ar_word_seq(cand):
                        seq_words = cand
                        span_end = tokens[j].end()
                        j += 1
                        continue
                    break
                break
            val = _parse_ar_word_seq(seq_words)
            if val is None:
                i += 1
                continue
            full_end, is_pct = _match_word_pct_suffix(text, span_end)
            is_curr = bool(
                _CURRENCY_PREFIX_RE.search(norm[max(0, claim_start - 10) : claim_start])
                or _CURRENCY_SUFFIX_RE.match(norm[full_end : min(len(norm), full_end + 12)])
            )
            if len(seq_words) == 1 and seq_words[0] in _AR_BARE_AMBIGUOUS and not (is_pct or is_curr):
                i = j
                continue
            if _overlaps((claim_start, full_end), used):
                i = j
                continue
            inferred_metric = _infer_claim_metric(norm, claim_start, full_end)
            # Skip colloquial Arabic idiom "مية في المية" when no metric cue is attached.
            if is_pct and seq_words in (["ميه"], ["مايه"]) and inferred_metric is None:
                i = j
                continue
            is_loss = val > Decimal("0") and _has_loss_cue(norm, claim_start)
            used.append((claim_start, full_end))
            claims.append(
                NumericClaim(
                    start=claim_start,
                    end=full_end,
                    raw_text=text[claim_start:full_end],
                    value=val,
                    is_percent=is_pct,
                    is_currency=is_curr,
                    is_loss=is_loss,
                    inferred_metric=inferred_metric,
                    raw_core=text[claim_start:span_end],
                )
            )
            i = j
            continue

        # English spelled-out numbers & fractional/article scale prefixes ("half a million", "a thousand").
        first_low = raw_tok.lower()
        if first_low in _EN_FRACTIONS or first_low == "a":
            mult_val = _EN_FRACTIONS.get(first_low, Decimal("1"))
            k = i + 1
            if first_low == "quarter" and k < len(tokens) and tokens[k].group(0).lower() == "of":
                k += 1
            if first_low in ("half", "quarter") and k < len(tokens) and tokens[k].group(0).lower() == "a":
                k += 1
            if k < len(tokens) and tokens[k].group(0).lower() in _EN_SCALES:
                scale_tok = tokens[k].group(0).lower()
                # Check simple whitespace gaps only
                gap_ok = all(
                    text[tokens[idx - 1].end() : tokens[idx].start()].strip() == ""
                    for idx in range(i + 1, k + 1)
                )
                if gap_ok:
                    span_end = tokens[k].end()
                    raw_val = mult_val * Decimal(_EN_SCALES[scale_tok])
                    val = Decimal(int(raw_val)) if raw_val == raw_val.to_integral_value() else raw_val
                    full_end, is_pct = _match_word_pct_suffix(text, span_end)
                    is_curr = bool(
                        _CURRENCY_PREFIX_RE.search(norm[max(0, m.start() - 10) : m.start()])
                        or _CURRENCY_SUFFIX_RE.match(norm[full_end : min(len(norm), full_end + 12)])
                    )
                    if not _overlaps((m.start(), full_end), used):
                        inferred_metric = _infer_claim_metric(norm, m.start(), full_end)
                        is_loss = val > Decimal("0") and _has_loss_cue(norm, m.start())
                        used.append((m.start(), full_end))
                        claims.append(
                            NumericClaim(
                                start=m.start(),
                                end=full_end,
                                raw_text=text[m.start() : full_end],
                                value=val,
                                is_percent=is_pct,
                                is_currency=is_curr,
                                is_loss=is_loss,
                                inferred_metric=inferred_metric,
                                raw_core=text[m.start() : span_end],
                            )
                        )
                    i = k + 1
                    continue
        if not _is_en_num_word(first_low):
            i += 1
            continue
        seq_words = [first_low]
        j = i + 1
        span_end = m.end()
        while j < len(tokens):
            gap = text[tokens[j - 1].end() : tokens[j].start()]
            if gap not in (" ", "-", "\t") and not (gap and gap.strip() == ""):
                break
            nxt_low = tokens[j].group(0).lower()
            if nxt_low == "and" and j + 1 < len(tokens):
                gap2 = text[tokens[j].end() : tokens[j + 1].start()]
                nxt2 = tokens[j + 1].group(0).lower()
                if gap2.strip() == "" and _is_en_num_word(nxt2):
                    cand = seq_words + [nxt2]
                    if _is_valid_en_word_seq(cand):
                        seq_words = cand
                        span_end = tokens[j + 1].end()
                        j += 2
                        continue
                break
            if _is_en_num_word(nxt_low):
                cand = seq_words + [nxt_low]
                if _is_valid_en_word_seq(cand):
                    seq_words = cand
                    span_end = tokens[j].end()
                    j += 1
                    continue
                break
            break
        val = _parse_en_word_seq(seq_words)
        if val is None:
            i += 1
            continue
        full_end, is_pct = _match_word_pct_suffix(text, span_end)
        is_curr = bool(
            _CURRENCY_PREFIX_RE.search(norm[max(0, m.start() - 10) : m.start()])
            or _CURRENCY_SUFFIX_RE.match(norm[full_end : min(len(norm), full_end + 12)])
        )
        inferred_metric = _infer_claim_metric(norm, m.start(), full_end)
        if len(seq_words) == 1 and seq_words[0] in _EN_BARE_AMBIGUOUS and not (is_pct or is_curr):
            if inferred_metric is None or _EN_TIME_UNIT_AFTER_RE.match(text[full_end : min(len(text), full_end + 16)]):
                i = j
                continue
        if _overlaps((m.start(), full_end), used):
            i = j
            continue
        is_loss = val > Decimal("0") and _has_loss_cue(norm, m.start())
        used.append((m.start(), full_end))
        claims.append(
            NumericClaim(
                start=m.start(),
                end=full_end,
                raw_text=text[m.start() : full_end],
                value=val,
                is_percent=is_pct,
                is_currency=is_curr,
                is_loss=is_loss,
                inferred_metric=inferred_metric,
                raw_core=text[m.start() : span_end],
            )
        )
        i = j

    return claims


def extract_numeric_claims(text: str, *, known_ids: set[str] | None = None) -> list[NumericClaim]:
    """Extract numeric claims (ranges, leading-dot decimals, units, scientific, Arabic digits, word numbers)."""
    if not text:
        return []
    norm = _normalize_digits(text)
    used: list[tuple[int, int]] = [(m.start(), m.end()) for m in _SKIP_SPAN_RE.finditer(norm)]
    claims: list[NumericClaim] = []
    ids = known_ids or set()

    # 1. Extract ranges first so "100-200" is never split into 100 and -200.
    for m in _RANGE_RE.finditer(norm):
        span = (m.start(), m.end())
        if _overlaps(span, used):
            continue
        lo_val, lo_pct, lo_ov = _parse_range_endpoint(m.group("lo"))
        hi_val, hi_pct, hi_ov = _parse_range_endpoint(m.group("hi"))
        overflow = lo_ov or hi_ov
        if not overflow and (lo_val is None or hi_val is None):
            continue
        is_pct = bool(m.group("pct")) or lo_pct or hi_pct
        is_curr = bool(
            _CURRENCY_PREFIX_RE.search(norm[max(0, m.start() - 10) : m.start()])
            or _CURRENCY_SUFFIX_RE.match(norm[m.end() : min(len(norm), m.end() + 12)])
        )
        used.append(span)
        claims.append(
            NumericClaim(
                start=m.start(),
                end=m.end(),
                raw_text=text[m.start() : m.end()],
                value=lo_val,
                is_range=True,
                range_high=hi_val,
                is_percent=is_pct,
                is_currency=is_curr,
                overflow=overflow,
                inferred_metric=_infer_claim_metric(norm, m.start(), m.end()),
                raw_core=m.group("lo"),
            )
        )

    # 2. Extract individual numeric tokens (including Arabic/EN word percentage suffixes).
    for m in _SINGLE_NUM_RE.finditer(norm):
        start, end = m.start(), m.end()
        if _overlaps((start, end), used):
            continue
        sign = m.group("sign") or ""
        if sign and _is_binary_subtraction_minus(norm, start):
            start += 1
            sign = ""
        if _is_skipped_identifier(norm, start, end, m, ids):
            continue
        raw_core = f"{sign}{m.group('core')}"
        scale_raw = m.group("scale") or ""
        inferred_metric = _infer_claim_metric(norm, start, end)
        ambiguous_scale = False
        is_pct = bool(m.group("pct"))
        if not is_pct:
            scale_mode = _classify_spaced_m_suffix(norm, start, end, scale_raw, inferred_metric)
            if scale_mode == "size":
                end -= len(scale_raw)
                scale_raw = ""
            elif scale_mode == "ambiguous":
                ambiguous_scale = True
            if not scale_raw:
                end, is_pct = _match_word_pct_suffix(text, end)
        val = _parse_decimal(raw_core, m.group("sci") or "", scale_raw)
        if not is_pct and not scale_raw and not (m.group("sci") or "") and val is not None:
            scaled_end, word_scale = _match_digit_word_scale(text, end)
            if word_scale is not None:
                scaled_val = val * word_scale
                if scaled_val.is_finite() and (scaled_val == Decimal("0") or abs(scaled_val.adjusted()) <= _MAX_ABS_EXPONENT):
                    val = Decimal(int(scaled_val)) if scaled_val == scaled_val.to_integral_value() else scaled_val
                    end = scaled_end
                    end, is_pct = _match_word_pct_suffix(text, end)
        overflow = val is None
        is_curr = bool(
            _CURRENCY_PREFIX_RE.search(norm[max(0, start - 10) : start])
            or _CURRENCY_SUFFIX_RE.match(norm[end : min(len(norm), end + 12)])
        )
        is_loss = (not sign) and (val is not None) and val > Decimal("0") and _has_loss_cue(norm, start)
        used.append((start, end))
        claims.append(
            NumericClaim(
                start=start,
                end=end,
                raw_text=text[start:end],
                value=val,
                is_percent=is_pct,
                is_currency=is_curr,
                is_loss=is_loss,
                overflow=overflow,
                ambiguous_scale=ambiguous_scale,
                inferred_metric=inferred_metric,
                raw_core=raw_core,
            )
        )

    # 3. Extract spelled-out Arabic & English number words (and word percentages).
    claims.extend(_extract_word_numeric_claims(text, norm, used))

    claims.sort(key=lambda c: c.start)

    # 4. Merge Arabic word-scale + "و" + smaller digit claim (e.g. "ألفين و٥٠٠" -> 2500).
    merged: list[NumericClaim] = []
    idx = 0
    while idx < len(claims):
        cur = claims[idx]
        if (
            idx + 1 < len(claims)
            and not cur.is_range
            and not cur.is_percent
            and not claims[idx + 1].is_range
            and not claims[idx + 1].is_percent
            and cur.value is not None
            and claims[idx + 1].value is not None
            and cur.value >= Decimal("1000")
            and Decimal("0") <= claims[idx + 1].value < Decimal("1000")
            and cur.raw_core
            and _norm_ar_word(cur.raw_core.split()[-1]) in (_AR_EXACT_SCALES.keys() | _AR_MULT_SCALES.keys())
            and re.fullmatch(r"\s+و\s*", text[cur.end : claims[idx + 1].start])
        ):
            nxt = claims[idx + 1]
            merged.append(
                NumericClaim(
                    start=cur.start,
                    end=nxt.end,
                    raw_text=text[cur.start : nxt.end],
                    value=cur.value + nxt.value,
                    is_percent=False,
                    is_currency=cur.is_currency or nxt.is_currency,
                    is_loss=cur.is_loss,
                    inferred_metric=cur.inferred_metric or nxt.inferred_metric,
                    raw_core=text[cur.start : nxt.end],
                )
            )
            idx += 2
            continue
        merged.append(cur)
        idx += 1
    return merged


def _entry_match_type(value: Decimal, is_percent: bool, entry: EvidenceEntry) -> str | None:
    try:
        if value == entry.value:
            return "exact"
        if is_percent and (entry.kind in ("percent", "ratio") or Decimal("-1") <= entry.value <= Decimal("1")):
            scaled = entry.value * Decimal("100")
            if value == scaled:
                return "percent_scaled"
            if value == value.to_integral_value() and abs(scaled - value) <= Decimal("0.5"):
                return "percent_rounded"
        if not is_percent and entry.kind == "percent" and abs(entry.value) > Decimal("1"):
            if value == entry.value / Decimal("100"):
                return "percent_scaled"
    except (InvalidOperation, Overflow):
        return None
    return None


def _verify_scalar(
    value: Decimal | None,
    is_percent: bool,
    inferred_metric: str | None,
    index: EvidenceIndex,
    *,
    is_loss: bool = False,
) -> tuple[str, str | None, tuple[str, ...], tuple[str, ...], str]:
    if value is None:
        return ("unsupported", None, (), (), "value out of representable range")
    if not index.entries:
        return ("unsupported", None, (), (), "no numeric evidence available")

    target_val = _safe_negate(value) if is_loss else value
    if target_val is None:
        return ("unsupported", None, (), (), "value out of representable range")

    matches = [(e, mt) for e in index.entries if (mt := _entry_match_type(target_val, is_percent, e)) is not None]
    if not matches:
        neg_val = _safe_negate(target_val)
        if target_val != Decimal("0") and neg_val is not None:
            neg_matches = [e for e in index.entries if _entry_match_type(neg_val, is_percent, e) is not None]
            if neg_matches:
                scoped = [e for e in neg_matches if inferred_metric and e.metric == inferred_metric]
                chosen = scoped or neg_matches
                return (
                    "sign_mismatch",
                    None,
                    tuple(dict.fromkeys(e.source for e in chosen)),
                    tuple(dict.fromkeys(e.field_path for e in chosen)),
                    f"opposite sign to evidence ({chosen[0].field_path}={chosen[0].raw})",
                )
        return ("unsupported", None, (), (), "value not found in evidence")

    if not index.strict_context:
        return (
            "grounded",
            matches[0][1],
            tuple(dict.fromkeys(e.source for e, _ in matches)),
            tuple(dict.fromkeys(e.field_path for e, _ in matches)),
            "",
        )

    # Metric-scoped matching: untyped (metric=None) evidence must NOT ground a named metric claim.
    if inferred_metric is not None:
        exact_metric = [(e, mt) for e, mt in matches if e.metric == inferred_metric]
        if exact_metric:
            return (
                "grounded",
                exact_metric[0][1],
                tuple(dict.fromkeys(e.source for e, _ in exact_metric)),
                tuple(dict.fromkeys(e.field_path for e, _ in exact_metric)),
                "",
            )
        conflict_metrics = sorted({e.metric or "untyped" for e, _ in matches})
        return (
            "metric_mismatch",
            None,
            tuple(dict.fromkeys(e.source for e, _ in matches)),
            tuple(dict.fromkeys(e.field_path for e, _ in matches)),
            f"claim metric '{inferred_metric}' conflicts with evidence metrics {conflict_metrics}",
        )

    distinct_metrics = {e.metric for e, _ in matches if e.metric is not None}
    if len(distinct_metrics) >= 2:
        return (
            "ambiguous",
            matches[0][1],
            tuple(dict.fromkeys(e.source for e, _ in matches)),
            tuple(dict.fromkeys(e.field_path for e, _ in matches)),
            f"matches multiple metrics {sorted(distinct_metrics)} without context",
        )

    return (
        "grounded",
        matches[0][1],
        tuple(dict.fromkeys(e.source for e, _ in matches)),
        tuple(dict.fromkeys(e.field_path for e, _ in matches)),
        "",
    )


def _matched_metrics_for_fields(fields: tuple[str, ...], index: EvidenceIndex) -> set[str | None]:
    fset = set(fields)
    return {e.metric for e in index.entries if e.field_path in fset}


def verify_claim(claim: NumericClaim, index: EvidenceIndex) -> ClaimVerification:
    if claim.overflow:
        return ClaimVerification(claim=claim, status="unsupported", reason="value out of representable range")
    if claim.ambiguous_scale:
        return ClaimVerification(
            claim=claim,
            status="unsupported",
            reason="ambiguous spaced 'M' suffix without size or financial context",
        )

    if claim.is_range:
        lo_res = _verify_scalar(claim.value, claim.is_percent, claim.inferred_metric, index)
        hi_res = _verify_scalar(claim.range_high, claim.is_percent, claim.inferred_metric, index)
        priority = {"unsupported": 4, "sign_mismatch": 3, "metric_mismatch": 2, "ambiguous": 1, "grounded": 0}
        status = lo_res[0] if priority[lo_res[0]] >= priority[hi_res[0]] else hi_res[0]
        sources = tuple(dict.fromkeys(lo_res[2] + hi_res[2]))
        fields = tuple(dict.fromkeys(lo_res[3] + hi_res[3]))
        reason = "; ".join(r for r in (lo_res[4], hi_res[4]) if r)

        # Require both endpoints of a range to share at least one concrete (non-None) metric.
        if status == "grounded" and index.strict_context:
            lo_metrics = _matched_metrics_for_fields(lo_res[3], index)
            hi_metrics = _matched_metrics_for_fields(hi_res[3], index)
            shared_typed = {m for m in (lo_metrics & hi_metrics) if m is not None}
            if not shared_typed:
                status = "metric_mismatch"
                reason = (
                    f"range endpoints lack a shared typed metric "
                    f"({sorted(str(m) for m in lo_metrics)} vs {sorted(str(m) for m in hi_metrics)})"
                )

        return ClaimVerification(
            claim=claim,
            status=status,
            match_type="range" if status == "grounded" else None,
            matched_sources=sources,
            matched_fields=fields,
            reason=reason,
        )

    status, mt, sources, fields, reason = _verify_scalar(
        claim.value, claim.is_percent, claim.inferred_metric, index, is_loss=claim.is_loss
    )
    return ClaimVerification(claim=claim, status=status, match_type=mt, matched_sources=sources, matched_fields=fields, reason=reason)


def _coerce_evidence(allowed: set[str] | EvidenceIndex | None) -> EvidenceIndex:
    if isinstance(allowed, EvidenceIndex):
        return allowed
    if allowed is None:
        return EvidenceIndex(strict_context=True)
    return EvidenceIndex.from_allowed_set(allowed)


def verify_text(
    text: str,
    evidence: set[str] | EvidenceIndex | None,
    *,
    strict_ambiguous: bool = False,
) -> GroundingReport:
    """Verify every numerical claim in *text* and return a full GroundingReport."""
    index = _coerce_evidence(evidence)
    if not text:
        return GroundingReport(cleaned_text=text or "")

    claims = extract_numeric_claims(text, known_ids=index.known_ids)
    verifications = [verify_claim(c, index) for c in claims]

    flags: list[str] = []
    ambiguous_flags: list[str] = []
    replacements: list[tuple[int, int, str]] = []

    for v in verifications:
        if v.status == "grounded":
            continue
        if v.status == "ambiguous":
            ambiguous_flags.append(v.claim.raw_text)
            if strict_ambiguous:
                flags.append(v.claim.raw_text)
                replacements.append((v.claim.start, v.claim.end, UNVERIFIED_MARKER))
            continue
        flags.append(v.claim.raw_text)
        replacements.append((v.claim.start, v.claim.end, UNVERIFIED_MARKER))

    cleaned = text
    for start, end, repl in sorted(replacements, key=lambda item: item[0], reverse=True):
        cleaned = f"{cleaned[:start]}{repl}{cleaned[end:]}"

    return GroundingReport(cleaned_text=cleaned, flags=flags, ambiguous_flags=ambiguous_flags, claims=verifications)


def audit_numbers(
    text: str,
    allowed: set[str] | EvidenceIndex | None,
    *,
    strict_ambiguous: bool = False,
) -> tuple[str, list[str]]:
    """Backwards-compatible wrapper returning ``(cleaned_text, flags)``."""
    report = verify_text(text, allowed, strict_ambiguous=strict_ambiguous)
    return report.cleaned_text, report.flags


def _merge_report(target: GroundingReport, part: GroundingReport) -> None:
    target.flags.extend(part.flags)
    target.ambiguous_flags.extend(part.ambiguous_flags)
    target.dropped_constraints.extend(part.dropped_constraints)
    target.claims.extend(part.claims)


def _audit_constraint_value(
    field_path: str,
    field_name: str,
    val: Any,
    index: EvidenceIndex,
    *,
    user_only: bool = False,
) -> ClaimVerification:
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
        claim = NumericClaim(start=0, end=0, raw_text=f"{field_path}={val!r}", value=None, raw_core=repr(val))
        return ClaimVerification(claim=claim, status="unsupported", reason="invalid constraint value type")

    dec = _parse_decimal(str(val))
    metric = _infer_metric_from_field(field_name)
    is_fraction_pct = field_name in _FRACTION_PCT_CONSTRAINTS
    claim = NumericClaim(
        start=0,
        end=0,
        raw_text=f"{field_path}={val}",
        value=dec,
        is_percent=False,
        is_currency=not is_fraction_pct,
        overflow=dec is None,
        inferred_metric=metric,
        raw_core=str(val),
    )
    if dec is None:
        return ClaimVerification(claim=claim, status="unsupported", reason="value out of representable range")
    if is_fraction_pct and not (Decimal("0") <= dec <= Decimal("1")):
        return ClaimVerification(claim=claim, status="unsupported", reason="percentage constraint must be a fraction in [0, 1]")
    if not is_fraction_pct and field_name != "cash_floor" and dec < Decimal("0"):
        return ClaimVerification(claim=claim, status="unsupported", reason="budget constraint must be non-negative")

    scoped_index = (
        EvidenceIndex(
            entries=[e for e in index.entries if e.source == "user:message"],
            known_ids=index.known_ids,
            strict_context=True,
        )
        if user_only
        else index
    )
    status, mt, sources, fields, reason = _verify_scalar(dec, False, metric, scoped_index)
    # Fractional percentages must match as fractional/scaled percent — never an unscaled integer "25".
    return ClaimVerification(claim=claim, status=status, match_type=mt, matched_sources=sources, matched_fields=fields, reason=reason)


def _record_constraint_entry(
    out: dict[str, Any],
    report: GroundingReport,
    key: str,
    cv: ClaimVerification,
    val: Any,
    remove_unsupported: bool,
    *,
    field_path: str | None = None,
) -> None:
    report.claims.append(cv)
    if cv.status == "grounded":
        out[key] = val
    else:
        report.flags.append(cv.claim.raw_text)
        if remove_unsupported:
            report.dropped_constraints.append(
                {
                    "field": field_path or key,
                    "key": key,
                    "value": val,
                    "status": cv.status,
                    "reason": cv.reason,
                }
            )
        else:
            out[key] = val


def _is_valid_prob(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val) and 0.0 <= float(val) <= 1.0


def audit_structured(
    data: Any,
    evidence: set[str] | EvidenceIndex | None,
    *,
    role: str | None = None,
    strict_ambiguous: bool = False,
    remove_unsupported_constraints: bool = True,
) -> tuple[Any, GroundingReport]:
    """Audit parsed JSON structures field-by-field without corrupting JSON syntax."""
    index = _coerce_evidence(evidence)
    report = GroundingReport()

    def walk(obj: Any, key_name: str = "", path: str = "") -> Any:
        if isinstance(obj, dict):
            # Validate causes_ranked[].prob if present on a cause entry.
            if "prob" in obj and ("cause_id" in obj or path.startswith("causes_ranked")):
                pv = obj["prob"]
                if not _is_valid_prob(pv):
                    pp = f"{path}.prob" if path else "prob"
                    cv = ClaimVerification(
                        claim=NumericClaim(start=0, end=0, raw_text=f"{pp}={pv!r}", value=None, raw_core=repr(pv)),
                        status="unsupported",
                        reason="probability must be a finite number in [0.0, 1.0]",
                    )
                    report.claims.append(cv)
                    report.flags.append(cv.claim.raw_text)
                    return None  # Caller omits invalid cause entry.

            out: dict[str, Any] = {}
            for k, v in obj.items():
                ks = str(k)
                cp = f"{path}.{ks}" if path else ks
                if role == "constraint_translator" and ks in _CONSTRAINT_NUMERIC_FIELDS:
                    cv = _audit_constraint_value(cp, ks, v, index, user_only=True)
                    _record_constraint_entry(out, report, ks, cv, v, remove_unsupported_constraints, field_path=cp)
                    continue
                if role == "constraint_translator" and ks in _CONSTRAINT_ID_LIST_FIELDS and isinstance(v, list):
                    clean_ids: list[Any] = []
                    for i, item in enumerate(v):
                        item_path = f"{cp}[{i}]"
                        if isinstance(item, str) and item.strip() and (
                            not index.strict_context or item.strip() in index.known_ids
                        ):
                            clean_ids.append(item)  # Preserve exact identifier without rewriting.
                            continue
                        reason = (
                            f"unknown identifier '{item}'"
                            if isinstance(item, str)
                            else "invalid identifier type"
                        )
                        cv = ClaimVerification(
                            claim=NumericClaim(start=0, end=0, raw_text=f"{item_path}={item!r}", value=None, raw_core=repr(item)),
                            status="unknown_identifier",
                            reason=reason,
                        )
                        report.claims.append(cv)
                        report.flags.append(cv.claim.raw_text)
                        if remove_unsupported_constraints:
                            report.dropped_constraints.append(
                                {
                                    "field": item_path,
                                    "key": ks,
                                    "value": item,
                                    "status": "unknown_identifier",
                                    "reason": reason,
                                }
                            )
                        else:
                            clean_ids.append(item)
                    out[ks] = clean_ids
                    continue
                if role == "constraint_translator" and ks == "pinned" and isinstance(v, dict):
                    clean_pins: dict[str, Any] = {}
                    for ad_id, amount in v.items():
                        pp = f"{cp}.{ad_id}"
                        if index.strict_context and str(ad_id).strip() not in index.known_ids:
                            reason = f"unknown identifier '{ad_id}'"
                            cv = ClaimVerification(
                                claim=NumericClaim(start=0, end=0, raw_text=f"{pp}={amount!r}", value=None, raw_core=repr(amount)),
                                status="unknown_identifier",
                                reason=reason,
                            )
                            _record_constraint_entry(
                                clean_pins, report, ad_id, cv, amount, remove_unsupported_constraints, field_path=pp
                            )
                            continue
                        cv = _audit_constraint_value(pp, "pinned", amount, index, user_only=True)
                        _record_constraint_entry(
                            clean_pins, report, ad_id, cv, amount, remove_unsupported_constraints, field_path=pp
                        )
                    out[ks] = clean_pins
                    continue
                if ks == "causes_ranked" and isinstance(v, list):
                    clean_causes = []
                    for i, item in enumerate(v):
                        audited_item = walk(item, ks, f"{cp}[{i}]")
                        if audited_item is not None:
                            clean_causes.append(audited_item)
                    out[ks] = clean_causes
                    continue
                out[ks] = walk(v, ks, cp)
            return out

        if isinstance(obj, list):
            return [walk(item, key_name, f"{path}[{i}]") for i, item in enumerate(obj)]

        if isinstance(obj, str):
            if key_name in _IDENTIFIER_SKIP_KEYS:
                return obj
            r = verify_text(obj, index, strict_ambiguous=strict_ambiguous)
            _merge_report(report, r)
            return r.cleaned_text

        return obj

    cleaned = walk(data)
    return cleaned, report
