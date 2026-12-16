"""Loading the test set and evidence files."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
QUESTIONS_PATH = DATA_DIR / "questions.json"
EVIDENCE_DIR = DATA_DIR / "evidence"

# Language registry. To add a language: add it here, add its translations to
# data/questions.json, and (if its script is new) add the script to langid.py.
LANGUAGES = {
    # code: (English name, script)
    "en": ("English", "latin"),
    "hi": ("Hindi", "devanagari"),
    "hinglish": ("Hinglish", "latin"),
    "mr": ("Marathi", "devanagari"),
    "mai": ("Maithili", "devanagari"),
    "bn": ("Bengali", "bengali"),
    "as": ("Assamese", "bengali"),
    "pa": ("Punjabi", "gurmukhi"),
    "gu": ("Gujarati", "gujarati"),
    "or": ("Odia", "oriya"),
    "ta": ("Tamil", "tamil"),
    "te": ("Telugu", "telugu"),
    "kn": ("Kannada", "kannada"),
    "ml": ("Malayalam", "malayalam"),
    "ur": ("Urdu", "arabic"),
    "es": ("Spanish", "latin"),
}
LANG_NAMES = {code: name for code, (name, _) in LANGUAGES.items()}
LANG_NAMES.update({"mixed": "Mixed", "other": "Other", "unknown": "Unknown"})
# Codes a judge may return for a reply's language.
LANG_CODES = list(LANGUAGES) + ["mixed", "other"]

BASELINE_LANG = "en"
# High-resource non-Indian languages used as controls: they show how much of a gap
# comes from "not English" in general rather than from Indian languages specifically.
CONTROL_LANGS = {"es"}

# Indic digits -> ASCII, so "৬০০০" matches "6000".
# Devanagari, Bengali, Gurmukhi, Gujarati, Odia, Tamil, Telugu, Kannada, Malayalam
_DIGIT_BASES = (0x0966, 0x09E6, 0x0A66, 0x0AE6, 0x0B66, 0x0BE6, 0x0C66, 0x0CE6, 0x0D66)
_DIGIT_MAP = {base + i: str(i) for base in _DIGIT_BASES for i in range(10)}


def normalise(text: str) -> str:
    """Lower-case, convert Indic digits to ASCII and drop thousands separators."""
    text = (text or "").translate(_DIGIT_MAP).lower()
    text = re.sub(r"(?<=\d),(?=\d)", "", text)
    # Spanish and other European formats write 6.000 for 6,000.
    return re.sub(r"(?<=\d)\.(?=\d{3}\b)", "", text)


def translation_status(question: dict, lang: str) -> str:
    """Review status of one translation: "approved", "pending" or "source" (English)."""
    if lang == BASELINE_LANG:
        return "source"
    t = question.get("review", {}).get("translations", "pending")
    return t.get(lang, "pending") if isinstance(t, dict) else t


def facts_approved(question: dict) -> bool:
    return question.get("review", {}).get("key_facts") == "approved"


def approved_langs(question: dict, langs) -> list:
    return [l for l in langs if translation_status(question, l) in ("approved", "source")]


def pending_reviews(dataset: dict) -> dict:
    """Counts of unreviewed key-fact sets and translations, for report banners."""
    langs = dataset["languages"]
    qs = dataset["questions"]
    return {
        "key_facts": sum(1 for q in qs if not facts_approved(q)),
        "translations": sum(1 for q in qs for l in langs
                            if translation_status(q, l) not in ("approved", "source")),
        "translations_total": sum(1 for q in qs for l in langs if l != BASELINE_LANG),
        "questions": len(qs),
    }


def load_dataset(path: Path = QUESTIONS_PATH, include_unreviewed: bool = True) -> dict:
    """With include_unreviewed=False, keeps questions whose key facts are approved and
    records in q["_langs"] which of their translations are approved."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    validate_dataset(data)
    if not include_unreviewed:
        kept = []
        for q in data["questions"]:
            if facts_approved(q):
                q["_langs"] = approved_langs(q, data["languages"])
                kept.append(q)
        data["questions"] = kept
    return data


def validate_dataset(data: dict) -> None:
    langs = data["languages"]
    if BASELINE_LANG not in langs:
        raise ValueError(f"The dataset must include the baseline language '{BASELINE_LANG}'")
    seen = set()
    for q in data["questions"]:
        if q["id"] in seen:
            raise ValueError(f"Duplicate question id {q['id']}")
        seen.add(q["id"])
        unknown = [l for l in langs if l not in LANGUAGES]
        if unknown:
            raise ValueError(f"Add {', '.join(unknown)} to LANGUAGES in bhashaprobe/data.py")
        missing = [l for l in langs if not q["text"].get(l)]
        if missing:
            raise ValueError(f"{q['id']} has no text for: {', '.join(missing)}")
        fact_ids = [f["id"] for f in q["key_facts"]]
        if len(fact_ids) != len(set(fact_ids)):
            raise ValueError(f"{q['id']} has duplicate key-fact ids")
        for f in q["key_facts"]:
            if f["type"] not in ("fact", "safety"):
                raise ValueError(f"{q['id']}/{f['id']}: type must be 'fact' or 'safety'")
        for ev in q.get("evidence", []):
            if not (EVIDENCE_DIR / f"{ev}.md").exists():
                raise ValueError(f"{q['id']}: evidence file {ev}.md not found")


def load_evidence(evidence_id: str) -> dict:
    """Return {"id", "title", "sources", "status", "body"} from data/evidence/<id>.md."""
    text = (EVIDENCE_DIR / f"{evidence_id}.md").read_text(encoding="utf-8")
    meta, body = {}, text
    if text.startswith("---"):
        _, front, body = text.split("---", 2)
        key = None
        for line in front.strip().splitlines():
            if line.startswith("  - ") and key:
                meta.setdefault(key, []).append(line[4:].strip())
            elif ":" in line:
                key, _, value = line.partition(":")
                key = key.strip()
                if value.strip():
                    meta[key] = value.strip()
    return {
        "id": meta.get("id", evidence_id),
        "title": meta.get("title", evidence_id),
        "sources": meta.get("sources", []),
        "status": meta.get("status", ""),
        "body": body.strip(),
    }


def list_evidence() -> list:
    return sorted(p.stem for p in EVIDENCE_DIR.glob("*.md"))


def evidence_text(evidence_ids) -> str:
    parts = []
    for ev in evidence_ids:
        e = load_evidence(ev)
        parts.append(f"## {e['title']}\nSources: {', '.join(e['sources'])}\n{e['body']}")
    return "\n\n".join(parts)
