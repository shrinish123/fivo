"""Call languages: the lines Fivo speaks before the LLM takes over.

The welcome ("Hi Sunita, Fivo here!") and the opening question are
rendered here, per language, and handed to Bolna as user_data so the
first thing a borrower hears is in their language. Everything after that
comes from the agent's per-language prompt (bolna/sync_agent.py).

English and Hindi have full prompts; the regional languages run on the
English prompt plus a "speak only <language>" rule (bolna/prompt_lang.md).
"""

from __future__ import annotations

from typing import Literal

CallLanguage = Literal["en", "hi", "mr", "ta", "bn", "te"]

# Display names, in the language itself after the English name.
NAMES: dict[str, str] = {
    "en": "English",
    "hi": "Hindi / Hinglish",
    "mr": "Marathi · मराठी",
    "ta": "Tamil · தமிழ்",
    "bn": "Bengali · বাংলা",
    "te": "Telugu · తెలుగు",
}

# For the regional prompts' "speak only" rule.
PROMPT_NAMES: dict[str, tuple[str, str]] = {
    "mr": ("Marathi", "Devanagari"),
    "ta": ("Tamil", "Tamil"),
    "bn": ("Bengali", "Bengali"),
    "te": ("Telugu", "Telugu"),
}

# Spoken when Bolna switches to the language mid-call, because the caller
# started speaking it (bolna/sync_agent.py, multilingual_config).
HANDOFF: dict[str, str] = {
    "en": "Sure, let's talk in English.",
    "hi": "ठीक है, हिंदी में बात करते हैं।",
    "mr": "ठीक आहे, मराठीत बोलूया.",
    "ta": "சரி, தமிழில் பேசலாம்.",
    "bn": "ঠিক আছে, বাংলায় কথা বলি।",
    "te": "సరే, తెలుగులో మాట్లాడుకుందాం.",
}

_GREETING = {
    "en": "Hi {name}, Fivo here!",
    "hi": "नमस्ते {name}, मैं Fivo!",
    "mr": "नमस्कार {name}, मी Fivo!",
    "ta": "வணக்கம் {name}, நான் Fivo!",
    "bn": "নমস্কার {name}, আমি Fivo!",
    "te": "నమస్కారం {name}, నేను Fivo!",
}

# (nothing logged yet, n things logged)
_DAILY = {
    "en": ("What did you spend on today?", "I see {n} thing{s} logged today. Anything else?"),
    "hi": ("आज क्या-क्या खर्चा हुआ?", "आज {n} खर्चे log हैं — और कुछ?"),
    "mr": ("आज काय काय खर्च झाला?", "आज {n} खर्च नोंदवले आहेत — आणखी काही?"),
    "ta": ("இன்று என்ன செலவு செய்தீர்கள்?", "இன்று {n} செலவுகள் பதிவாகியுள்ளன — வேறு ஏதாவது?"),
    "bn": ("আজ কী কী খরচ হলো?", "আজ {n}টা খরচ লেখা আছে — আর কিছু?"),
    "te": ("ఈరోజు ఏమేమి ఖర్చు చేశారు?", "ఈరోజు {n} ఖర్చులు రాసి ఉన్నాయి — ఇంకేమైనా?"),
}

# (lead with top category, lead without, question)
_REVIEW = {
    "en": (
        "Your week in one line: {total} rupees spent, mostly on {top}.",
        "Your week in one line: {total} rupees spent.",
        "How did the week feel?",
    ),
    "hi": (
        "इस हफ़्ते {total} रुपये खर्च हुए, सबसे ज़्यादा {top} पर।",
        "इस हफ़्ते {total} रुपये खर्च हुए।",
        "हफ़्ता कैसा रहा?",
    ),
    "mr": (
        "या आठवड्यात {total} रुपये खर्च झाले, सर्वात जास्त {top} वर.",
        "या आठवड्यात {total} रुपये खर्च झाले.",
        "आठवडा कसा गेला?",
    ),
    "ta": (
        "இந்த வாரம் {total} ரூபாய் செலவு, அதிகமாக {top}-க்கு.",
        "இந்த வாரம் {total} ரூபாய் செலவு.",
        "வாரம் எப்படி இருந்தது?",
    ),
    "bn": (
        "এই সপ্তাহে {total} টাকা খরচ হয়েছে, সবচেয়ে বেশি {top}-এ।",
        "এই সপ্তাহে {total} টাকা খরচ হয়েছে।",
        "সপ্তাহটা কেমন গেল?",
    ),
    "te": (
        "ఈ వారం {total} రూపాయలు ఖర్చయ్యాయి, ఎక్కువగా {top} మీద.",
        "ఈ వారం {total} రూపాయలు ఖర్చయ్యాయి.",
        "వారం ఎలా గడిచింది?",
    ),
}

# Reminder: template, then "when" for tomorrow / today / overdue n / in n days.
_REMINDER = {
    "en": (
        "Quick reminder — your {name} {what} of {amount} is {when}. Will you be able to pay it?",
        ("due tomorrow", "due today", "overdue by {n} days", "due in {n} days"),
    ),
    "hi": (
        "एक छोटी सी याद — आपकी {name} की {amount} की EMI {when}। भर पाएँगे?",
        ("कल है", "आज है", "{n} दिन से बाकी है", "{n} दिन में है"),
    ),
    "mr": (
        "एक छोटी आठवण — तुमचा {name} चा {amount} चा हप्ता {when}. भरता येईल का?",
        ("उद्या आहे", "आज आहे", "{n} दिवस थकला आहे", "{n} दिवसांनी आहे"),
    ),
    "ta": (
        "ஒரு சிறிய நினைவூட்டல் — உங்கள் {name} {amount} தவணை {when}. செலுத்த முடியுமா?",
        ("நாளை", "இன்று", "{n} நாட்களாக நிலுவையில் உள்ளது", "{n} நாட்களில்"),
    ),
    "bn": (
        "একটা ছোট্ট মনে করিয়ে দেওয়া — আপনার {name}-এর {amount} কিস্তি {when}। দিতে পারবেন?",
        ("কাল", "আজ", "{n} দিন বাকি পড়ে আছে", "{n} দিন পরে"),
    ),
    "te": (
        "చిన్న గుర్తు — మీ {name} {amount} వాయిదా {when}. కట్టగలరా?",
        ("రేపు", "ఈరోజు", "{n} రోజులుగా బాకీ ఉంది", "{n} రోజుల్లో"),
    ),
}


def _lang(language: str) -> str:
    return language if language in _GREETING else "en"


def greeting(language: str, name: str) -> str:
    return _GREETING[_lang(language)].format(name=name)


def daily_opener(language: str, logged: int) -> str:
    empty, some = _DAILY[_lang(language)]
    return some.format(n=logged, s="s" if logged > 1 else "") if logged else empty


def review_opener(language: str, total: str, top: str | None) -> str:
    with_top, without, question = _REVIEW[_lang(language)]
    lead = with_top.format(total=total, top=top) if top else without.format(total=total)
    return f"{lead} {question}"


def reminder_opener(language: str, name: str, amount: str, days: int, *, card: bool) -> str:
    template, whens = _REMINDER[_lang(language)]
    tomorrow, today, overdue, later = whens
    when = (
        tomorrow
        if days == 1
        else today
        if days == 0
        else overdue.format(n=-days)
        if days < 0
        else later.format(n=days)
    )
    what = "card bill" if card else "EMI"
    return template.format(name=name, what=what, amount=amount, when=when)
