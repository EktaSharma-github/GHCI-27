"""Heuristic language identification for the smoke test.

Script detection separates Bengali, Telugu, Devanagari and Latin text.
Within Devanagari, marker words separate Hindi, Maithili and Marathi.
Within Latin script, marker words separate English from romanised Hindi (Hinglish).

This is a first pass for a smoke test, not a validated classifier. Use the
optional LLM judge in run_smoke_test.py, or a dedicated tool such as
AI4Bharat IndicLID, and spot-check by hand before reporting results.
"""

import re
from collections import Counter

SCRIPT_RANGES = {
    "devanagari": (0x0900, 0x097F),
    "bengali": (0x0980, 0x09FF),
    "telugu": (0x0C00, 0x0C7F),
}

# Common function words. Kept to words that are frequent and distinctive,
# avoiding forms shared between Hindi and Maithili (e.g. "मे", "की", "आ").
MAITHILI_MARKERS = {
    "अछि", "छैक", "छथि", "छी", "छल", "छलाह", "अहाँ", "अहांक", "हमर", "हमरा",
    "एहि", "ओहि", "एकर", "ओकर", "कोना", "सकैत", "भेटैत", "होइत", "करैत", "रहल",
    "केँ", "सँ", "कतेक", "नहि", "जाइत", "बच्चा", "सभ", "चाही", "करू", "दियौ", "लेल",
}
HINDI_MARKERS = {
    "है", "हैं", "था", "थे", "थी", "आप", "आपको", "आपके", "आपका", "सकते", "सकता",
    "सकती", "होता", "होती", "होते", "करें", "नहीं", "लिए", "चाहिए", "यह", "वह",
    "इसके", "इसमें", "को", "मेरे", "मेरा", "मुझे", "जाता", "जाती", "रहा", "रही", "कैसे", "कितना", "बहुत",
}
MARATHI_MARKERS = {
    "आहे", "आहेत", "नाही", "आणि", "करा", "तुम्ही", "तुमच्या", "साठी", "मध्ये", "हे", "असते",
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

# Letters from Devanagari to Telugu, excluding the danda (U+0964) and
# double danda (U+0965) so "है।" is read as "है".
WORD_RE = re.compile("[\\w'ऀ-ॣ०-౿]+", re.UNICODE)


def script_counts(text: str) -> Counter:
    counts = Counter()
    for ch in text:
        cp = ord(ch)
        for name, (lo, hi) in SCRIPT_RANGES.items():
            if lo <= cp <= hi:
                counts[name] += 1
                break
        else:
            if ch.isascii() and ch.isalpha():
                counts["latin"] += 1
    return counts


def _marker_hits(words, markers) -> int:
    return sum(1 for w in words if w in markers)


def detect(text: str) -> dict:
    """Return {"lang": code, "confidence": "high"|"low", "detail": {...}}.

    Codes: en, hinglish, hi, mai, mr, bn, te, mixed, unknown.
    """
    if not text or not text.strip():
        return {"lang": "unknown", "confidence": "low", "detail": {"reason": "empty"}}

    scripts = script_counts(text)
    total = sum(scripts.values())
    if total == 0:
        return {"lang": "unknown", "confidence": "low", "detail": {"reason": "no letters"}}

    top_script, top_n = scripts.most_common(1)[0]
    share = top_n / total
    detail = {"scripts": dict(scripts), "top_script_share": round(share, 2)}

    if top_script == "bengali":
        return {"lang": "bn", "confidence": "high" if share > 0.6 else "low", "detail": detail}
    if top_script == "telugu":
        return {"lang": "te", "confidence": "high" if share > 0.6 else "low", "detail": detail}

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
            return {"lang": "unknown", "confidence": "low", "detail": detail}
        runner_up = sorted(hits.values())[-2]
        # A Maithili answer that slips into Hindi part-way through is a finding
        # in its own right, so report it as mixed rather than picking a side.
        if hits["mai"] and hits["hi"] and min(hits["mai"], hits["hi"]) >= 0.4 * max(hits["mai"], hits["hi"]):
            return {"lang": "mixed", "confidence": "low", "detail": detail}
        confidence = "high" if best_n >= 3 and best_n >= 2 * runner_up else "low"
        return {"lang": best, "confidence": confidence, "detail": detail}

    # Latin script: English or Hinglish
    hits = {
        "hinglish": _marker_hits(words, HINGLISH_MARKERS),
        "en": _marker_hits(words, ENGLISH_MARKERS),
    }
    detail["markers"] = hits
    if hits["hinglish"] == 0 and hits["en"] == 0:
        return {"lang": "unknown", "confidence": "low", "detail": detail}
    # Hinglish freely mixes in English words, so a modest share of Hindi
    # function words is enough to call it Hinglish.
    ratio = hits["hinglish"] / (hits["hinglish"] + hits["en"])
    detail["hinglish_ratio"] = round(ratio, 2)
    if ratio >= 0.35:
        lang = "hinglish"
    else:
        lang = "en"
    confidence = "high" if (ratio >= 0.5 or ratio <= 0.15) else "low"
    return {"lang": lang, "confidence": confidence, "detail": detail}
