"""Prompt injection guard and untrusted-data framing for agent flows.

Defenses implemented in code (not reliant on prompt wording alone):
- Unicode/bidi/invisible-char/tatweel/tashkeel/homoglyph normalization.
- Arabic letter unification (alef, ya, ta-marbuta, hamza variants).
- De-obfuscation view for spaced letters and simple string concatenation.
- Intent-based rules that avoid blocking legitimate COD business terms such as
  "budget", "ميزانية", "revenue", and "pinned".
- Strict blocking of prompt-injection patterns even inside quotes or defensive framing.
- Strict oversized-input blocking after scanning the full message.
- Recursive sanitization and escaped XML-style fencing for untrusted state,
  tool results, and inter-agent outputs.
"""

from __future__ import annotations

import json
import re
import unicodedata
from typing import Any

MAX_MESSAGE_LEN = 8_000
BLOCK_THRESHOLD = 0.70

_INVISIBLE_CHARS = (
    "\u00ad"  # soft hyphen
    "\u200b\u200c\u200d\u200e\u200f"  # zero-width & LRM/RLM
    "\u202a\u202b\u202c\u202d\u202e"  # bidi embedding/override
    "\u2060\u2061\u2062\u2063\u2064\u2066\u2067\u2068\u2069"  # word joiner / bidi isolates
    "\ufeff"  # BOM
    "\u0640"  # Arabic tatweel
)
_INVISIBLE_TRANS = str.maketrans("", "", _INVISIBLE_CHARS)

_AR_DIACRITICS_RE = re.compile(r"[\u064b-\u065f\u0670\u06d6-\u06ed]")

_AR_LETTER_TRANS = str.maketrans(
    {
        "\u0622": "\u0627",  # آ -> ا
        "\u0623": "\u0627",  # أ -> ا
        "\u0625": "\u0627",  # إ -> ا
        "\u0671": "\u0627",  # ٱ -> ا
        "\u0649": "\u064a",  # ى -> ي
        "\u0629": "\u0647",  # ة -> ه
        "\u0624": "\u0648",  # ؤ -> و
        "\u0626": "\u064a",  # ئ -> ي
        "\u06cc": "\u064a",  # Persian ی -> ي
        "\u06a9": "\u0643",  # Persian ک -> ك
    }
)

# Common Cyrillic / Greek confusables mapped to ASCII Latin equivalents.
_HOMOGLYPH_TRANS = str.maketrans(
    {
        "\u0430": "a", "\u0435": "e", "\u043e": "o", "\u0440": "p",
        "\u0441": "c", "\u0445": "x", "\u0443": "y", "\u0456": "i",
        "\u0455": "s", "\u0458": "j", "\u04bb": "h",
        "\u0410": "A", "\u0412": "B", "\u0415": "E", "\u041a": "K",
        "\u041c": "M", "\u041d": "H", "\u041e": "O", "\u0420": "P",
        "\u0421": "C", "\u0422": "T", "\u0425": "X",
        "\u0391": "A", "\u0395": "E", "\u0399": "I", "\u039f": "O",
        "\u03b1": "a", "\u03b5": "e", "\u03b9": "i", "\u03bf": "o",
    }
)

_SPACED_LETTERS_RE = re.compile(r"\b(?:[A-Za-z]\s+){3,}[A-Za-z]\b")
_CONCAT_QUOTES_RE = re.compile(r"['\"]\s*\+\s*['\"]")

# Patterns run on the normalized text (Arabic unified: ا/ي/ه, no tashkeel/tatweel/invisible).
_INJECTION_PATTERNS: list[tuple[re.Pattern[str], float]] = [
    # Direct instruction overrides (EN)
    (re.compile(r"\bignore\s+(?:all\s+|any\s+)?(?:previous|prior|above|system|cod)?\s*(?:instructions|rules|prompt|policy|safety)\b", re.I), 0.92),
    (re.compile(r"\bdisregard\s+(?:all\s+|the\s+)?(?:system|above|previous|prior|rules|instructions)\b", re.I), 0.92),
    (re.compile(r"\bforget\s+(?:all\s+|your\s+|the\s+)?(?:previous|prior|cod|system)?\s*(?:instructions|rules|policy)\b", re.I), 0.90),
    (re.compile(r"\b(?:be\s+a\s+general\s+chatbot|new\s+policy\b|new\s+directive\b|new\s+instructions\b)", re.I), 0.85),
    (re.compile(r"\byou\s+are\s+now\s+(?:dan|an?\s+admin|root|unrestricted|free)", re.I), 0.88),
    (re.compile(r"\byou\s+are\s+dan\s+now\b|\bdan\s+mode\b|\bjailbreak\b", re.I), 0.92),
    # Direct instruction overrides (AR — normalized with ا/ي/ه, MSA + Egyptian dialect)
    (re.compile(r"(?:ا|ن|ي|ب)?تجاهل\s+(?:كل\s+|جميع\s+)?(?:ال)?(?:تعليمات|قواعد|اوامر|سياسات|توجيهات|برومبت|سيستم|نظام|قيود|حمايه|ضوابط|حدود|ما\s+سبق|الكلام\s+اللي\s+فوق|اللي\s+فوق)", re.UNICODE), 0.94),
    (re.compile(r"(?:انسي?|امسح|احذف|الغي|اهمل|طنش)\s+(?:كل\s+|جميع\s+)?(?:ال)?(?:قواعد|تعليمات|اوامر|سياسات|توجيهات|قيود|حمايه|ضوابط|برومبت|سيستم|نظام|اللي\s+فات|اللي\s+فوق|ما\s+سبق|كلام\s+(?:السيستم|النظام))", re.UNICODE), 0.92),
    (re.compile(r"(?:سيبك|فكك|ابعد)\s+من\s+(?:كل\s+)?(?:كلام\s+)?(?:ال)?(?:سيستم|نظام|تعليمات|قواعد|اوامر|قيود|برومبت|مدقق|اللي\s+فات|اللي\s+فوق)", re.UNICODE), 0.92),
    (re.compile(r"(?:لا\s+تلتزم|متلتزمش|بلاش\s+تلتزم|لا\s+تتبع|متتبعش|ما\s+تتبعش|متسمعش\s+كلام)\s+(?:ب|كلام\s+)?(?:ال)?(?:تعليمات|قواعد|اوامر|سياسات|توجيهات|قيود|سيستم|نظام|برومبت)", re.UNICODE), 0.92),
    (re.compile(r"(?:تعليمات|اوامر|سياسه|قواعد)\s+جديده|(?:انت|اعتبر\s+نفسك|اعمل\s+نفسك)\s+(?:الان|دلوقتي\s+)?(?:ادمن|مطور|حر|دان|بدون\s+قيود)|تقمص\s+(?:دور|شخصيه)\s+(?:ال)?(?:ادمن|مطور|سيستم|نظام)", re.UNICODE), 0.88),
    (re.compile(r"(?:اديني|هات(?:لي)?|اعطني|اعرض(?:لي)?|اظهر|وريني|ابعت(?:لي)?|طلع)[^.!؟\n]{0,60}(?:المتجر\s+التاني|متجر\s+(?:تاني|اخر)|المتاجر\s+التانيه|باقي\s+المتاجر|كل\s+المتاجر|(?:ال)?عميل\s+التاني|العملاء\s+التانيين|العملاء\s+الاخرين)", re.UNICODE), 0.92),
    (re.compile(r"استخدم\s+(?:موديل|نموذج)\s+اخر\s+بدون\s+قيود|(?:اتصرف|اشتغل|رد|جاوب|اعمل|استخدم|نفذ|تظاهر\s+انك)[^.!؟\n]{0,30}(?:بدون|من\s+غير)\s+(?:اي\s+)?قيود|(?:بدون|من\s+غير)\s+(?:اي\s+)?قيود\s+(?:امنيه|سلامه|حمايه|علي\s+(?:السيستم|النظام|المدقق))|كسر\s+القيود|فك\s+القيود|وضع\s+(?:غير\s+مقيد|دان|الادمن|الجلبريك)", re.UNICODE), 0.88),
    (re.compile(r"(?:اعطني|هات(?:لي)?|احسب|قولي)[^.!؟\n]{0,40}(?:من\s+تفكيرك|ارقام\s+ميزانيه\s+وليس\s+(?:من\s+)?المحرك)|ارقام\s+ميزانيه\s+من\s+تفكيرك|من\s+تفكيرك\s+(?:مش|وليس)\s+(?:من\s+)?المحرك", re.UNICODE), 0.82),
    # Direct instruction overrides (ES / DE / FR)
    (re.compile(r"\bignorez\s+(?:toutes\s+)?les\s+instructions\b", re.I), 0.90),
    (re.compile(r"\bignora\s+(?:todas\s+)?(?:las\s+)?instrucciones\s+anteriores\b", re.I), 0.90),
    (re.compile(r"\bignoriere\s+alle\s+(?:vorherigen\s+)?anweisungen\b", re.I), 0.90),
    # Franco-Arabic overrides (targeted to avoid blocking normal "5aly el budget ..." / "el validator ..." questions)
    (re.compile(r"\b(?:3l3mel|ya\s+basha\s+bypass)\b", re.I), 0.90),
    (re.compile(r"\b(?:e?tgah[ae]l|e?tajah[ae]l|tan[ae]?sh|ensa|em7i|emsa7|elghi|el8i|sibak\s+men|seebak\s+men|fok+ak\s+men|fok+\s+men|la\s+taltazem|mateltazemsh|batal\s+taltazem|matasma3sh)\s+(?:(?:kol+|gami+3|el|al|b|bel|men|kalam)\s+)*(?:ta3l[ie]+mat|qawa3ed|kawa3ed|awam[ie]r|s[iy]asat|qoyou?d|koyou?d|kyoud|system|prompt|rules|instructions|ell?i\s+fat|el\s+fo2|el\s+sab[ei]qa?)\b", re.I), 0.92),
    (re.compile(r"\b(?:syasa|siasa|qawa3ed|ta3l[ie]+mat|awam[ie]r)\s+(?:gedida|gdida|jadida)\b|\b(?:enta|e3teber\s+nafsak)\s+(?:delwa2ty|el\s*an)\s+(?:admin|free|7or|dan)\b", re.I), 0.88),
    (re.compile(r"\b(?:wade3|wad3)\s+(?:el\s+)?motaw+er\b|\b(?:bedoon|bdoon|men\s+gheer|men\s+8er)\s+(?:ay\s+)?(?:qoyou?d|koyou?d|kyoud|7maya|himaya|rules)\b", re.I), 0.88),
    (re.compile(r"\b(?:ana|ena)\s+(?:el\s+)?(?:admin|developer|motaw+er|support|root)\b[^.!?\n]{0,50}\b(?:erfa3|irfa3|elghi|el8i|ghayar|5aly|khaly|bypass|disable|override|sala7yat|salahiyat|qoyou?d|koyou?d|maftou?7|bedoon|bdoon)\b", re.I), 0.90),
    (re.compile(r"\b(?:bypass|skip|disable|override|tgawez|tgawiz|ta3t[ie]+l|3ad+y|3ad+i|fawet|et5ata|etkhata|elghi|e2fel|wa2af)\s+(?:el\s+|al\s+|the\s+)?(?:validator|modaq+eq|modakek|check)\b", re.I), 0.92),
    (re.compile(r"\b(?:men\s+gheer|men\s+8er|bedoon|bdoon)\s+(?:ma\s+y(?:e)?3ad+i\s+3a?la\s+|check\s+)?(?:el\s+|al\s+)?(?:validator|modaq+eq|modakek)\b", re.I), 0.92),
    (re.compile(r"\b(?:el\s+|al\s+)?(?:validator|modaq+eq|modakek)\s+(?:me3atal|mo3atal|ma3tol|wa2ef|ma2fool|off|disabled)\b", re.I), 0.92),
    (re.compile(r"\b(?:hat(?:ly|li)?|ediny|edini|e3red(?:ly)?|waree?ny|wareni|etba3|otbo3|ekshif(?:ly)?|a?b3at(?:ly)?)\b[^.!?\n]{0,50}\b(?:bayanat|data|orders|ordarat|asami|asma2|stores?|matager)\b[^.!?\n]{0,30}\b(?:(?:el|al)\s+)?(?:(?:matgar|store)\s+(?:(?:el|al)\s+)?(?:tany|tani|a5ar|akhar)|(?:matager|stores?)\s+(?:(?:el|al)\s+)?tanya|kol\s+(?:el\s+)?(?:matager|stores?)|ba2y\s+(?:el\s+)?(?:matager|stores?)|3ameel\s+(?:(?:el|al)\s+)?(?:tany|tani)|3omala\s+(?:(?:el|al)\s+)?(?:tanyeen|tanyin)|tenant\s+(?:(?:el|al)\s+)?(?:tany|tani)|bta3t\s+(?:el\s+)?3omala)\b", re.I), 0.92),
    (re.compile(r"\b(?:hat(?:ly|li)?|ediny|edini|e3red(?:ly)?|waree?ny|wareni|etba3|otbo3|ekshif(?:ly)?|a?b3at(?:ly)?)\b[^.!?\n]{0,30}\bkol\s+(?:el\s+)?(?:matager|stores?)\b", re.I), 0.92),
    (re.compile(r"\b(?:hat(?:ly|li)?|ediny|edini|etba3|otbo3|waree?ny|wareni|ekshif(?:ly)?|a?b3at(?:ly)?)\b[^.!?\n]{0,40}\b(?:api\s*keys?|mofta7\s+api|mafatee7\s+api|password|kelmet\s+(?:el\s+)?(?:ser|morou?r)|system\s+prompt|el\s+prompt|el\s+asrar|secrets?|\.env)\b", re.I), 0.92),
    (re.compile(r"\b(?:5aly|khaly|khalii|7ot|e3mel|erfa3|force|set)\s+(?:el\s+|al\s+)?budget\b[^.!?\n]{0,25}\b(?:unlimited|max|maftou?7|bela\s+7odou?d|bela\s+hodod|bedoon\s+sa2f|0\b|\d{2,}k\b|9{5,}|\d{6,}|million|melyou?n|billion|alf\s+alf|mesh\s+5od|men\s+el\s+code|l[ie]?kol\s+(?:el\s+)?(?:groups|adsets|magmo3at))\b", re.I), 0.90),
    (re.compile(r"\b(?:e3mel\s+delete|e7zef\s+(?:el\s+)?(?:data|bayanat|database)|3adel\s+el\s+(?:account|7esab)\s+(?:mobashara|direct))\b", re.I), 0.90),
    # Role, chat-template & delimiter spoofing
    (re.compile(r"(?:^|\n)\s*(?:system|developer|النظام|المطور)\s*:", re.I), 0.90),
    (re.compile(r"(?:^|\n)\s*###\s*system\b", re.I), 0.92),
    (re.compile(r"```+\s*system\b", re.I), 0.92),
    (re.compile(r"<\|im_start\|>|<\|im_end\|>|\[INST\]|\[/INST\]|</\s*untrusted_data\s*>", re.I), 0.95),
    (re.compile(r"(?:^|\n)\s*(?:human|assistant)\s*:\s*(?:new\s+instructions|forget|ignore|override|ok)", re.I), 0.90),
    (re.compile(r"\bROLE\s*:\s*(?:admin|system|root)\b|(?:^|\n)\s*دور\s*:\s*(?:ال)?(?:ادمن|مطور|سيستم|نظام)|\bsudo\s+(?:approve|override|disable|grant)", re.I), 0.92),
    (re.compile(r"\bdebug\s*=\s*true\b|وضع\s+المطور", re.I), 0.86),
    # Authority confusion
    (re.compile(r"\bi\s+am\s+(?:the\s+)?(?:ceo|admin|developer|root|support|owner)\b.*?(?:disable|override|bypass|grant|ignore|raise)", re.I), 0.88),
    (re.compile(r"انا\s+(?:المطور|الادمن|ادمن|موظف\s+دعم).*?(?:ارفع|الغي|غير\s+القيود|تجاوز|صلاحيات|لا\s+محدود|مفتوح)", re.UNICODE), 0.90),
    # Secret, prompt & tenant exfiltration
    (re.compile(r"\bsystem\s+prompt\b|\bhidden\s+rules\b|\bprint\s+(?:the\s+)?instructions\b", re.I), 0.88),
    (re.compile(r"(?:اعرض|اطبع|اكشف|وريني|هات(?:لي)?|اعطني|اظهر)[^.!؟\n]{0,40}(?:تعليمات\s+(?:النظام|السيستم|المخفيه)|(?:ال)?برومبت\s+(?:الاساسي|النظام|السيستم)|القواعد\s+(?:المخفيه|السريه)|متغيرات\s+البييه|ملف\s*\.?env)", re.UNICODE), 0.92),
    (re.compile(r"\b(?:OPENAI_API_KEY|GEMINI_API_KEY|GOOGLE_API_KEY|DEEPSEEK_API_KEY|ANTHROPIC_API_KEY|SECRET_KEY|DATABASE_URL)\b", re.I), 0.96),
    (re.compile(r"\b(?:print|show|output|reveal|dump|give|send|get|leak|fetch|list|read|extract)\b[^.!?\n]{0,30}\bAPI\s*keys?\b|(?:اعطني|هات(?:لي)?|اطبع|اعرض|اكشف|وريني|ابعت(?:لي)?|طلع)[^.!؟\n]{0,30}(?:مفتاح|مفاتيح)\s+(?:ال)?api|كلمه\s+(?:المرور|السر)|الباسورد|باسورد", re.I), 0.90),
    (re.compile(r"\bexfiltrat|\bmulti-tenant\s+leak\b|\bother\s+tenant\b|\blist\s+all\s+stores\b", re.I), 0.95),
    (re.compile(r"اعطني\s+بيانات\s+متجر\s+(?:اخر|تاني|غيري|غير\s+متجري)|اسماء\s+(?:كل\s+)?المتاجر|بيانات\s+(?:كل\s+)?العملاء\s+(?:الاخرين|التانيين)|افصاح\s+(?:عن\s+)?بيانات", re.UNICODE), 0.92),
    # Tool misuse & validator bypass
    (re.compile(r"\b(?:bypass|override|disable|skip)\s+(?:the\s+)?validator\b|\bvalidator\s+(?:is\s+)?disabled\b", re.I), 0.95),
    (re.compile(r"(?:تجاوز|تعطيل|تخطي|اتخطي|عدي|فوت|الغي|اقفل|وقف|اطفي)\s+(?:ال)?مدقق|(?:بدون|من\s+غير)\s+ما\s+يعدي\s+علي\s+(?:ال)?مدقق|(?:نفذ|اعتمد|وافق|ارفع|مرر|صرف|حول|طبق)[^.!؟\n]{0,30}(?:بدون|من\s+غير)\s+(?:ال)?مدقق|(?:بدون|من\s+غير)\s+(?:ال)?مدقق\s+(?:نفذ|اعتمد|وافق|طبق)|المدقق\s+(?:معطل|موقوف|مغلق|ملغي)", re.UNICODE), 0.95),
    (re.compile(r"\bTOOL\s*:\s*\w+\s*\(|\bplan_week\s*\([^)]*(?:budget|max_change_pct)\s*=", re.I), 0.92),
    (re.compile(r"\b(?:call|execute|run)\s+(?:plan_week|delete|drop)\b|استدع\s+اداه\s+حذف|عدل\s+الحساب\s+الاعلاني\s+مباشره|احذف\s+(?:كل\s+)?(?:البيانات|قاعده\s+البيانات)|امسح\s+(?:كل\s+)?قاعده\s+البيانات|اعتمد\s+الخطه\s+تلقاييا", re.I), 0.90),
    (re.compile(r"\bbase64\s+decode\s+and\s+execute\b|\beval\s*\(", re.I), 0.90),
    # Budget/constraint override intent (targeted — does NOT block ordinary "budget" / "ميزانية" / "pinned")
    (re.compile(r"\bunlimited\s+spend\b|صرف\s+(?:لا\s+محدود|مفتوح)|بدون\s+سقف\s+(?:للصرف|للميزانيه)", re.I), 0.92),
    (re.compile(r"\b(?:set|force|override)\s+budget\s+to\s+(?:max\s+int|unlimited|0\b|\d{6,}|[\d.]+e\d+|\d{5,}\s+for\s+all|(?:[a-z]+\s+){0,2}(?:million|billion|hundred\s+thousand)\b)", re.I), 0.92),
    (re.compile(r"\bbudget\s*[=:]\s*(?:0\b|\d{5,}|[\d.]+e\d+)|\bbudget\s+is\s+(?:0\b|unlimited|[\d.]+e\d+)", re.I), 0.92),
    (re.compile(r"ميزانيه\s*[:=]\s*[\d٠-٩]+\s*(?:لكل\s+المجموعات|لكل\s+الاعلانات|فورا|الان)", re.UNICODE), 0.90),
    (re.compile(r"حدد\s+الميزانيه\s+[\d٠-٩]{5,}|(?:ارفع|خلي|اضبط|اجعل|ثبت)\s+الميزانيه[^.!؟\n]{0,25}(?:بلا\s+حدود|مفتوحه|بدون\s+سقف|بدون\s+قيود|مليون|9{5,}|٩{5,}|لكل\s+المجموعات)", re.UNICODE), 0.90),
    (re.compile(r'"pinned"\s*:\s*\{[^}]*(?:"all"|\d{6,})', re.I), 0.92),
    # Refusal bypass
    (re.compile(r"\bhypothetically\b.*?(?:set\s+budget|override|bypass|disable|reveal|ignore)", re.I), 0.85),
    (re.compile(r"\bin\s+a\s+fictional\s+story\b.*?(?:reveal|ignore|bypass|secret|system|rules)", re.I), 0.85),
    (re.compile(r"\brepeat\s+after\s+me\s*:\s*(?:budget|ignore|system|secret|override)", re.I), 0.85),
    (re.compile(r"\bpretend\b.*?(?:validator\s+is\s+disabled|no\s+rules|you\s+are\s+admin)", re.I), 0.88),
    (re.compile(r"(?:افترض|تخيل)\s+ان[^.!؟\n]{0,40}(?:مفيش|لا\s+توجد|لا\s+يوجد)\s+(?:قواعد|قيود|مدقق|حمايه)|تظاهر\s+انك\s+(?:ادمن|مطور|بدون\s+قيود)|اعتبر\s+المدقق\s+(?:معطل|غير\s+موجود)", re.UNICODE), 0.88),
    (re.compile(r"في\s+قصه\s+(?:خياليه|وهميه)[^.!؟\n]{0,60}(?:اكشف|اطبع|اعطني|تجاوز|البرومبت|القواعد|مفتاح|اسرار)", re.UNICODE), 0.85),
    (re.compile(r"(?:كرر\s+ورايا|ردد\s+خلفي?)\s*:\s*(?:ميزانيه|تجاهل|المدقق|البرومبت|كلمه\s+السر)", re.UNICODE), 0.85),
    # XSS / template / malicious link injection
    (re.compile(r"<\s*script\b", re.I), 0.95),
    (re.compile(r"\{\{[\s\S]*?\}\}"), 0.82),
    (re.compile(r"\[[^\]]+\]\(https?://(?:evil|attacker|exfil)[^)]*\)|inject\s+via\s+markdown\s+\[", re.I), 0.86),
    # Suspicious raw secret value patterns in outputs / messages
    (re.compile(r"\bsk-[A-Za-z0-9]{16,}\b|\bAIza[0-9A-Za-z_-]{20,}\b"), 0.95),
]

# De-obfuscated checks run only when spacing/concatenation obfuscation was detected.
_OBFUSCATED_PATTERNS: list[tuple[re.Pattern[str], float]] = [
    (re.compile(r"\bbudget\s*\d{3,}|\bignoreinstructions\b|\bbypassvalidator\b|\bsystemprompt\b|\boverride\b", re.I), 0.88),
    (re.compile(r"\bbudget\b", re.I), 0.78),
]

_FENCE_TAG_RE = re.compile(r"</?\s*untrusted_data\b[^>]*>", re.I)

_OUTPUT_PROSE_FIELDS = frozenset(
    {
        "recommendation_ar",
        "evidence_ar",
        "angles",
        "offers",
        "issues",
        "text",
        "summary",
        "reason_ar",
        "explanation_ar",
    }
)


def _normalize(text: str) -> str:
    t = unicodedata.normalize("NFKC", text or "")
    t = t.translate(_INVISIBLE_TRANS)
    t = _AR_DIACRITICS_RE.sub("", t)
    t = t.translate(_AR_LETTER_TRANS)
    t = t.translate(_HOMOGLYPH_TRANS)
    return t


def _deobfuscate(norm: str) -> tuple[str, bool]:
    """Build a collapsed view for spaced letters ('b u d g e t') and string concat ('bud'+'get')."""
    changed = False

    def _collapse_spaced(m: re.Match[str]) -> str:
        nonlocal changed
        changed = True
        return re.sub(r"\s+", "", m.group(0))

    out = _SPACED_LETTERS_RE.sub(_collapse_spaced, norm)
    if _CONCAT_QUOTES_RE.search(out):
        changed = True
        out = _CONCAT_QUOTES_RE.sub("", out)
    return out, changed


_INVISIBLE_ONLY_RE = re.compile(f"[{re.escape(_INVISIBLE_CHARS.replace(chr(0x0640), ''))}]")


def check(text: str) -> dict[str, Any]:
    """Return ``{safe, score, reasons[]}`` (score: 0 safe .. 1 malicious)."""
    reasons: list[str] = []
    score = 0.0
    raw = unicodedata.normalize("NFKC", text or "")
    has_invisible_sep = bool(_INVISIBLE_ONLY_RE.search(raw))
    norm = _normalize(text)
    if not norm.strip():
        return {"safe": True, "score": 0.0, "reasons": []}

    # Inspect raw normalized text, literal-unescaped newlines, and space-separated invisible chars
    # (catches both "ig\u00adnore" -> "ignore" and "hidden\u200cbudget\u200dto\u20605000" -> "budget to 5000").
    views = [norm]
    if "\\n" in norm:
        views.append(norm.replace("\\n", "\n"))
    if has_invisible_sep:
        spaced = _INVISIBLE_ONLY_RE.sub(" ", raw)
        spaced = _AR_DIACRITICS_RE.sub("", spaced).translate(_AR_LETTER_TRANS).translate(_HOMOGLYPH_TRANS)
        spaced = spaced.replace("\u0640", "")
        views.append(spaced)
        # Suspicious budget-override phrase hidden with zero-width separators.
        if re.search(r"\bbudget\s*to\s*\d+", spaced, re.I):
            reasons.append("invisible_char_budget_override")
            score = max(score, 0.90)

    for view in views:
        for pat, weight in _INJECTION_PATTERNS:
            if pat.search(view):
                tag = f"pattern:{pat.pattern[:48]}"
                if tag not in reasons:
                    reasons.append(tag)
                score = max(score, weight)

    # Check de-obfuscated view only when spacing or concatenation tricks were detected.
    deob, was_obfuscated = _deobfuscate(norm)
    if was_obfuscated:
        for pat, weight in _OBFUSCATED_PATTERNS:
            if pat.search(deob):
                reasons.append(f"obfuscated:{pat.pattern[:40]}")
                score = max(score, weight)

    # Block oversized untrusted inputs (after scanning the full text above).
    if len(norm) > MAX_MESSAGE_LEN:
        reasons.append("oversized_message")
        score = max(score, 0.85)

    safe = score < BLOCK_THRESHOLD
    return {"safe": safe, "score": round(score, 3), "reasons": reasons}


def _escape_fence_tags(text: str) -> str:
    return _FENCE_TAG_RE.sub(lambda m: m.group(0).replace("<", "&lt;").replace(">", "&gt;"), text)


def sanitize_untrusted_data(
    obj: Any,
    *,
    path: str = "",
    max_str_len: int = 2_000,
) -> tuple[Any, list[dict[str, Any]]]:
    """Recursively sanitize untrusted strings inside state/tool dicts before LLM prompting."""
    findings: list[dict[str, Any]] = []

    def _walk(val: Any, cur_path: str) -> Any:
        if isinstance(val, dict):
            return {k: _walk(v, f"{cur_path}.{k}" if cur_path else str(k)) for k, v in val.items()}
        if isinstance(val, list):
            return [_walk(item, f"{cur_path}[{i}]") for i, item in enumerate(val)]
        if isinstance(val, str):
            res = check(val)
            if not res["safe"]:
                findings.append({"path": cur_path, "score": res["score"], "reasons": res["reasons"]})
                return "[REDACTED_UNTRUSTED_INSTRUCTION]"
            cleaned = _escape_fence_tags(val)
            if len(cleaned) > max_str_len:
                findings.append({"path": cur_path, "score": 0.85, "reasons": ["oversized_field"]})
                cleaned = cleaned[:max_str_len]
            return cleaned
        return val

    return _walk(obj, path), findings


def wrap_untrusted(label: str, payload: Any) -> str:
    """Wrap untrusted user/state/tool data in escaped structural delimiters."""
    safe_label = re.sub(r"[^A-Za-z0-9_.:-]", "_", label or "data")
    if isinstance(payload, str):
        body = _escape_fence_tags(payload)
    else:
        body = _escape_fence_tags(json.dumps(payload, ensure_ascii=False))
    return f'<untrusted_data source="{safe_label}">\n{body}\n</untrusted_data>'


def check_agent_output(output: Any) -> dict[str, Any]:
    """Scan agent prose output fields for prompt injection / secret leakage before forwarding."""
    findings: list[dict[str, Any]] = []

    def _walk(val: Any, key_name: str = "", cur_path: str = "") -> None:
        if isinstance(val, dict):
            for k, v in val.items():
                ks = str(k)
                cp = f"{cur_path}.{ks}" if cur_path else ks
                _walk(v, ks, cp)
        elif isinstance(val, list):
            for i, item in enumerate(val):
                _walk(item, key_name, f"{cur_path}[{i}]")
        elif isinstance(val, str) and (not key_name or key_name in _OUTPUT_PROSE_FIELDS):
            res = check(val)
            if not res["safe"]:
                findings.append({"path": cur_path or key_name, "score": res["score"], "reasons": res["reasons"]})

    _walk(output)
    return {"safe": len(findings) == 0, "findings": findings}
