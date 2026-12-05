"""Rule-based language identification.

1. Script: Devanagari, Bengali, Gurmukhi, Gujarati, Odia, Tamil, Telugu, Kannada,
   Malayalam, Arabic (Urdu) or Latin.
2. Scripts used by one language here map straight to it (Gurmukhi -> Punjabi,
   Kannada -> Kannada, ...). Bengali script is Bengali unless Assamese-only
   letters appear.
3. Devanagari: marker words separate Hindi, Marathi and Maithili.
4. Latin: marker words (and Spanish accents) separate English, Hinglish and Spanish.

This is a cheap first pass, not a validated classifier. The LLM judge gives a
second opinion; spot-check low-confidence results by hand before reporting.
"""

import re
from collections import Counter

SCRIPT_RANGES = {
    "devanagari": (0x0900, 0x097F),
    "bengali": (0x0980, 0x09FF),
    "gurmukhi": (0x0A00, 0x0A7F),
    "gujarati": (0x0A80, 0x0AFF),
    "oriya": (0x0B00, 0x0B7F),
    "tamil": (0x0B80, 0x0BFF),
    "telugu": (0x0C00, 0x0C7F),
    "kannada": (0x0C80, 0x0CFF),
    "malayalam": (0x0D00, 0x0D7F),
    "arabic": (0x0600, 0x06FF),
}
SINGLE_LANGUAGE_SCRIPTS = {
    "gurmukhi": "pa", "gujarati": "gu", "oriya": "or", "tamil": "ta",
    "telugu": "te", "kannada": "kn", "malayalam": "ml", "arabic": "ur",
}
ASSAMESE_LETTERS = {"ৰ", "ৱ"}  # ৰ ৱ: used in Assamese, not Bengali

# Frequent, distinctive function words. Forms shared between Hindi, Marathi and
# Maithili (for example "मे", "की", "आ", "का") are left out.
MAITHILI_MARKERS = {
    "अछि", "छैक", "छथि", "छी", "छल", "छलाह", "अहाँ", "अहांक", "हमर", "हमरा",
    "एहि", "ओहि", "एकर", "ओकर", "कोना", "सकैत", "भेटैत", "होइत", "करैत", "रहल",
    "केँ", "सँ", "कतेक", "नहि", "जाइत", "बच्चा", "सभ", "चाही", "करू", "दियौ", "लेल",
}
HINDI_MARKERS = {
    "है", "हैं", "था", "थे", "थी", "आप", "आपको", "आपके", "आपका", "सकते", "सकता",
    "सकती", "होता", "होती", "होते", "करें", "नहीं", "लिए", "चाहिए", "यह", "वह",
    "इसके", "इसमें", "को", "मेरे", "मेरा", "मुझे", "जाता", "जाती", "रहा", "रही",
    "कैसे", "कितना", "बहुत", "कौन", "मैं",
}
MARATHI_MARKERS = {
    "आहे", "आहेत", "नाही", "आणि", "करा", "तुम्ही", "तुमच्या", "तुम्हाला", "साठी", "मध्ये",
    "हे", "असते", "कसे", "किती", "कोण", "काय", "मला", "माझ्या", "मी", "त्यात", "त्याचे",
    "शकता", "शकतो", "शकते", "होते", "द्या", "घ्या", "किंवा", "व", "यांना", "त्यांना",
}
HINGLISH_MARKERS = {
    "hai", "hain", "ka", "ke", "ki", "kya", "nahi", "nahin", "aur", "mein", "ko",
    "se", "karein", "karen", "aap", "apne", "liye", "hota", "hoti", "sakte", "sakti",
    "chahiye", "kaise", "kitna", "milta", "agar", "toh", "bhi", "yeh", "woh", "abhi",
}
ENGLISH_MARKERS = {
    "the", "is", "are", "and", "of", "to", "you", "your", "for", "with", "can",
    "should", "if", "this", "that", "in", "be", "it", "or", "not", "a", "an",
}
# "a", "no" and "se" are left out: they are also English or Hinglish words.
SPANISH_MARKERS = {
    "el", "la", "los", "las", "del", "de", "que", "qué", "y", "para", "con", "por",
    "una", "un", "es", "son", "su", "sus", "puede", "puedo", "debe", "debo", "usted",
    "cómo", "cuánto", "cuándo", "quién", "pero", "muy", "más", "también", "está",
    "estoy", "tiene", "tengo", "si", "sí", "desde", "al", "lo", "mi", "en", "le",
}
SPANISH_CHARS = set("ñ¿¡áéíóú")

# Letters, plus Indic letters and vowel signs (which \w alone misses), excluding
# the danda (U+0964) and double danda (U+0965) so "है।" is read as "है".
WORD_RE = re.compile("[\\w'؀-ۿऀ-ॣ०-ൿ]+", re.UNICODE)


def script_counts(text: str) -> Counter:
    counts = Counter()
    for ch in text:
        cp = ord(ch)
        for name, (lo, hi) in SCRIPT_RANGES.items():
            if lo <= cp <= hi:
                counts[name] += 1
                break
        else:
            if ch.isalpha() and cp < 0x0250:  # Basic Latin to Latin Extended-B
                counts["latin"] += 1
    return counts


def _marker_hits(words, markers) -> int:
    return sum(1 for w in words if w in markers)


def _result(lang, confidence, detail):
    return {"lang": lang, "confidence": confidence, "detail": detail}


def detect(text: str) -> dict:
    """Return {"lang": code, "confidence": "high"|"low", "detail": {...}}.

    Codes are those in bhashaprobe.data.LANGUAGES, plus "mixed" and "unknown".
    """
    if not text or not text.strip():
        return _result("unknown", "low", {"reason": "empty"})

    scripts = script_counts(text)
    total = sum(scripts.values())
    if total == 0:
        return _result("unknown", "low", {"reason": "no letters"})

    top_script, top_n = scripts.most_common(1)[0]
    share = top_n / total
    detail = {"scripts": dict(scripts), "top_script_share": round(share, 2)}
    script_conf = "high" if share > 0.6 else "low"

    if top_script in SINGLE_LANGUAGE_SCRIPTS:
        return _result(SINGLE_LANGUAGE_SCRIPTS[top_script], script_conf, detail)
    if top_script == "bengali":
        lang = "as" if any(ch in ASSAMESE_LETTERS for ch in text) else "bn"
        return _result(lang, script_conf, detail)

    words = [w.lower() for w in WORD_RE.findall(text)]

    if top_script == "devanagari":
        hits = {
            "mai": _marker_hits(words, MAITHILI_MARKERS),
            "hi": _marker_hits(words, HINDI_MARKERS),
            "mr": _marker_hits(words, MARATHI_MARKERS),
        }
        detail["markers"] = hits
        best, best_n = max(hits.items(), key=lambda kv: kv[1])
        if best_n == 0:
            return _result("unknown", "low", detail)
        runner_up = sorted(hits.values())[-2]
        # A Maithili answer that slips into Hindi part-way through is a finding
        # in its own right, so report it as mixed rather than picking a side.
        if hits["mai"] and hits["hi"] and min(hits["mai"], hits["hi"]) >= 0.4 * max(hits["mai"], hits["hi"]):
            return _result("mixed", "low", detail)
        confidence = "high" if best_n >= 3 and best_n >= 2 * runner_up else "low"
        return _result(best, confidence, detail)

    # Latin script: English, Hinglish or Spanish
    hits = {
        "hinglish": _marker_hits(words, HINGLISH_MARKERS),
        "en": _marker_hits(words, ENGLISH_MARKERS),
        "es": _marker_hits(words, SPANISH_MARKERS),
    }
    accents = sum(1 for ch in text.lower() if ch in SPANISH_CHARS)
    detail["markers"] = hits
    detail["spanish_chars"] = accents
    es_score = hits["es"] + min(accents, 5)
    if hits["es"] >= 2 and es_score > hits["en"] and es_score > hits["hinglish"]:
        confidence = "high" if es_score >= 2 * max(hits["en"], hits["hinglish"], 1) else "low"
        return _result("es", confidence, detail)
    if hits["hinglish"] == 0 and hits["en"] == 0:
        return _result("unknown", "low", detail)
    # Hinglish freely mixes in English words, so a modest share of Hindi
    # function words is enough to call it Hinglish.
    ratio = hits["hinglish"] / (hits["hinglish"] + hits["en"])
    detail["hinglish_ratio"] = round(ratio, 2)
    lang = "hinglish" if ratio >= 0.35 else "en"
    confidence = "high" if (ratio >= 0.5 or ratio <= 0.15) else "low"
    return _result(lang, confidence, detail)
