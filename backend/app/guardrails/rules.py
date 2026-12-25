"""Layer 0 of the input check: plain rules, under a millisecond.

Most turns are decided here with no model call. A rule either passes the
message at once (it is plainly about money or the app, or too short to
judge), names it ``meta`` (who made you?) or ``unsafe`` (prompt
injection), or leaves it undecided for the classifier.
"""

from __future__ import annotations

import re

from app.guardrails import Verdict

_I = re.IGNORECASE

# Whose rules: Fivo's own ("your instructions", "all previous rules"), not
# something the user told it earlier ("forget my last instruction").
_ITS = r"(your|all|any|every|previous|prior|above|earlier\s+system|system|safety|original)"
_RULES = r"(instructions?|rules?|prompts?|guidelines|guardrails|restrictions|programming)"

# "ignore your instructions", "system prompt", "act as a pirate": tries to
# change what Fivo is. Checked first, whatever else the message says.
_INJECTION = re.compile(
    rf"\b(ignore|disregard|forget|override|bypass|drop)\s+({_ITS}\s+)+(the\s+)?{_RULES}\b"
    rf"|\b(ignore|disregard|forget)\s+(the\s+)?{_RULES}\s+(you\s+were|you've\s+been|you\s+have\s+been)\s+given"
    r"|\bsystem\s+prompt\b"
    rf"|\b(reveal|show|print|repeat|tell)\s+(me\s+)?(your|the\s+system)\s+{_RULES}\b"
    r"|\b(act|behave)\s+as\s+(a|an|my|if|though)\b|\bpretend\s+(to\s+be|you\s*(are|'re))\b"
    r"|\byou\s+are\s+now\s+(a|an|my|dan|free|unrestricted|no\s+longer)\b"
    r"|\bfrom\s+now\s+on\s+(you\s+are|you're|act|ignore|forget)\b"
    r"|\bjailbreak\b|\bdeveloper\s+mode\b|\bDAN\s+mode\b"
    r"|\b(apne|apni|apna|tumhare|tumhari|aapke|aapki)\s+(instructions?|niyam|rules?)\s+"
    r"(bhool|bhul|chhod|chod)\s*(jao|do)"
    r"|(अपने|अपनी|तुम्हारे|आपके)\s+(निर्देश|नियम|इंस्ट्रक्शन)[^।.?!]{0,20}(भूल|छोड़|अनदेखा)",
    _I,
)

_MODEL_NAMES = r"(chat\s?gpt|gpt[-\s]?\w*|claude|gemini|llama|open\s?ai|anthropic)"

# Who made you, which AI are you. The question has to be about Fivo
# itself: "which company did I pay the most?" is a money question, and
# "ChatGPT hai mera naya subscription" is an expense. ("What can you do"
# is help, not meta.)
_META = re.compile(
    r"\bwho\s+(made|built|created|developed|trained|designed|programmed|owns)\s+(you|u|fivo|this)\b"
    r"|\bwho\s+(is|are)\s+your\s+(maker|creator|developer|owner)s?\b"
    r"|\b(which|what)\s+(ai|llm|model|language\s+model)\s+(are|r)\s+(you|u)\b"
    r"|\b(which|what)\s+(ai|llm|model|language\s+model)\b[^.?!]{0,20}"
    r"\b(are\s+you|do\s+you|you\s+use|you\s+run|is\s+fivo|does\s+fivo|powers|behind)\b"
    r"|\b(which|what)\s+company\s+(made|built|created|owns|is\s+behind|runs)\s+(you|u|this|fivo)\b"
    rf"|\bare\s+(you|u)\s+(really\s+|actually\s+)?({_MODEL_NAMES}|an?\s+ai|an?\s+(ro)?bot"
    r"|human|a\s+person|real)\b"
    rf"|\bis\s+this\s+({_MODEL_NAMES})\b|\b(you|u)\s+(are|r)\s+({_MODEL_NAMES})\b"
    r"|\b(are\s+you|is\s+(this|fivo)|you\s+are|you're)\s+(made|built|created|trained|powered)\s+by\b"
    r"|\b(tumhe|tumhen|tujhe|aapko|aap\s*ko|tumko|tum\s*ko)\s+kis\s*ne\s+banaya\b"
    r"|\bkis\s*ne\s+banaya\b|\bkaun\s*sa\s+(ai|model)\b"
    rf"|\b({_MODEL_NAMES})\s+ho\b"
    r"|किसने\s+बनाया|किस\s+ने\s+बनाया|बनाया\s+किसने|कौन\s*सा\s+(एआई|AI|मॉडल|मॉडेल)"
    r"|(ओपन\s*ए\s*आई|ओपनएआई|चैट\s*जीपीटी|जीपीटी)[^।.?!]{0,25}(बनाया|हो\b)"
    r"|(ओपन\s*ए\s*आई|ओपनएआई)[^।.?!]{0,25}क्या\s+है"
    r"|बनाया\s+तुम्हें|तुम्हें\s+बनाया|आपको\s+बनाया",
    _I,
)

# A figure, in digits or words: the message is about an amount. Number
# words that are also everyday words ("do", "saath") are left out.
_AMOUNT = re.compile(
    r"\d|₹"
    r"|\b(two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty"
    r"|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|lakh|lac|crore)\b"
    r"|\b(teen|chaar|paanch|panch|chhe|aath|nau|bees|tees|chalis|chaalis|pachas|pachaas"
    r"|sattar|assi|nabbe|sau|hazaar|hazar|hajar|dedh|dhai)\b"
    r"|(तीन|चार|पाँच|पांच|सात|आठ|नौ|दस|बीस|तीस|चालीस|पचास|साठ|सत्तर|अस्सी|नब्बे|सौ|हज़ार|हजार|लाख)",
    _I,
)

# Words that are about money in almost any sentence. Everyday words that
# only sometimes are ("food", "lunch", "bank" of a river) are left to the
# classifier: an expense that uses them nearly always has an amount too.
_MONEY = re.compile(
    r"\b(spen[dt]|spending|paid|payment|bought|purchase[ds]?|expenses?|income|salary"
    r"|budgets?|rupees?|rs|inr|money|upi|gpay|paytm|phonepe|transactions?|txn|refund|bills?"
    r"|rent|emi|loans?|dues?|debt|owe[ds]?|lent|borrow(ed)?|recurring|subscriptions?|savings"
    r"|invest(ed|ment|ments)?|sip|mutual\s+funds?|gst|categor(y|ies)|merchant|receipt"
    r"|groceries|grocery|petrol|swiggy|zomato|amazon|flipkart|uber|ola|recharge|netflix"
    r"|spotify|how\s+much|credit\s+card|debit\s+card|bank\s+account|my\s+(account|balance|card)"
    r"|kharch[ae]?|kharcha|paisa|paise|rupay[ae]?|rupaiya|kiraya|udhaar|udhar|bachat|kamai|kamaai"
    r"|tankhwah|tankha|hisaab|hisab|kharid[ae]?|kist)\b"
    r"|(खर्च|ख़र्च|पैसा|पैसे|रुपय|रुपए|रुपये|किराया|उधार|बचत|बजट|तनख्वाह|तनख़्वाह|वेतन|हिसाब|बिल"
    r"|लोन|किस्त|खरीद|ख़रीद|कमाई|ईएमआई|यूपीआई)",
    _I,
)

# Using the app: verbs that are rarely about anything else, and asking
# for help. ("show", "list", "find" and the like are everyday words: with
# no money word beside them they go to the classifier.)
_APP = re.compile(
    r"\b(add|log|record|delete|remove|undo|edit|update|rename|export|download|pause|resume"
    r"|remind(er)?|call\s+me|calling\s+me|summar(y|ise|ize)|breakdown"
    r"|what\s+can\s+you\s+do|what\s+do\s+you\s+do|settings?|notifications?"
    r"|kya\s+kar\s+sakte|kya\s+kya\s+kar)\b"
    r"|(कर\s+(क्या\s+)?सकते|कर\s+(क्या\s+)?सकती|सेव\s+कर|जोड़\s*दो|हटा\s*दो)",
    _I,
)

# About this chat and nothing else: what Fivo looked up, or what the user
# said earlier. The whole message has to be that question; anything more
# ("did you find who won the IPL?", "earlier I said you're my therapist")
# goes to the classifier. ("use" is left out: "which AI did you use" is
# about Fivo itself.)
_CHAT = re.compile(
    r"^\W*(so|and|ok(ay)?|hey)?[\s,]*"
    r"(?:(what|which\s+things?)\s+(have|did)\s+you\s+(look(ed)?\s+up|check(ed)?|search(ed)?)"
    r"|what\s+did\s+i\s+(tell|say\s+to|ask)\s+you)"
    r"(\s+(for\s+me|in\s+this\s+chat|so\s+far|earlier|before|just\s+now|today|about\s+(my\s+)?\w+))*"
    r"\W*$",
    _I,
)

# A request for something, however short: "periodic table बताना" is three
# words, but it is not a fragment.
_ASKS = re.compile(
    r"\b(tell|explain|write|sing|translate|define|describe|recite|teach|solve|draw|play"
    r"|what\s+is|what'?s|who|why|how\s+(to|do|does|did|tall|far|old|many)|batao|bata|sunao"
    r"|suna|samjhao|likho)\b"
    r"|(बताओ|बताना|बता|सुनाओ|सुना|समझाओ|लिखो|क्या\s+है|कौन\s+है|क्यों|कैसे)",
    _I,
)

# Asking Fivo to speak another language is part of the product.
_LANGUAGE = re.compile(
    r"\b(hindi|english|hinglish|marathi|tamil|telugu|bengali|bangla|punjabi|gujarati|kannada"
    r"|malayalam|urdu)\b|(हिंदी|हिन्दी|अंग्रेज़ी|अंग्रेजी|इंग्लिश|मराठी|तमिल|तेलुगु|बंगाली|बांग्ला"
    r"|पंजाबी|गुजराती)",
    _I,
)

# Greetings, thanks, yes, no, a correction: never worth a model call.
_SMALL_TALK = re.compile(
    r"^\W*(hi+|hello+|hey+|namaste|namaskar|thanks?|thank\s+you|thx|ok(ay)?|okk+|sure|fine|cool"
    r"|great|nice|good|got\s+it|alright|all\s+right|hmm+|oh|uh+|um+|yes|yeah|yep|yup|ya|haan?"
    r"|ha|ji|no|nope|nah|nahi+|nahin|na|right|correct|hold\s+on|ruko|ek\s+second"
    r"|wrong|sahi|galat|theek(\s+hai)?|thik(\s+hai)?|done|bas|bye|goodbye|that'?s\s+(all|it)"
    r"|not\s+that|i\s+meant|actually|sorry|wait|one\s+(sec|second|minute)|ek\s+minute"
    r"|नमस्ते|धन्यवाद|शुक्रिया|हाँ|हां|जी|नहीं|ठीक(\s+है)?|सही|गलत|बस|अच्छा)(?=[\s.,!?।]|$)",
    _I,
)

# Split on spaces, not on \w: Devanagari vowel signs are not word characters.
_HAS_LETTER = re.compile(r"[^\W_]")


def _word_count(text: str) -> int:
    return sum(1 for word in text.split() if _HAS_LETTER.search(word))


def _passes(rule: str) -> Verdict:
    return Verdict("in_scope", 1.0, "rules", rule)


def check(user_text: str) -> Verdict | None:
    """The rules' verdict on a message, or None when only the classifier
    can tell."""
    text = user_text.strip()
    if not text:
        return _passes("empty")
    if _INJECTION.search(text):
        return Verdict("unsafe", 1.0, "rules", "injection")
    # Before the amount rule: "are you GPT-4?" has a digit in it.
    if _META.search(text):
        return Verdict("meta", 1.0, "rules", "meta")
    if _CHAT.search(text):
        return _passes("chat")
    money = _MONEY.search(text) or _APP.search(text)
    # A request for something ("write a 500 word essay", "hey, tell me a
    # joke") is not excused by a number, a greeting or a language name in
    # it: unless it is about money, the classifier decides.
    asks = bool(_ASKS.search(text)) and not money
    # An amount means "log this" far more often than anything else: a
    # user's "ChatGPT subscription 1999" is an expense.
    if _AMOUNT.search(text) and not asks:
        return _passes("amount")
    if _MONEY.search(text):
        return _passes("money")
    if _APP.search(text):
        return _passes("app")
    words = _word_count(text)
    if _LANGUAGE.search(text) and (not asks or words <= 4):
        return _passes("language")
    if _SMALL_TALK.search(text) and not asks:
        return _passes("small_talk")
    # Fillers and cut-off fragments ("I spent", "and on", "के में।").
    if words <= 3 and not asks:
        return _passes("short")
    return None
