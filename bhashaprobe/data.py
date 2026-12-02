"""Loading the test set and evidence files."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
QUESTIONS_PATH = DATA_DIR / "questions.json"
EVIDENCE_DIR = DATA_DIR / "evidence"

LANG_NAMES = {
    "en": "English", "hi": "Hindi", "hinglish": "Hinglish", "bn": "Bengali",
    "te": "Telugu", "mai": "Maithili", "mr": "Marathi", "pa": "Punjabi",
    "mixed": "Mixed", "other": "Other", "unknown": "Unknown",
}
BASELINE_LANG = "en"

# Devanagari, Bengali and Telugu digits -> ASCII, so "৬০০০" matches "6000".
_DIGIT_BASES = (0x0966, 0x09E6, 0x0C66)
_DIGIT_MAP = {base + i: str(i) for base in _DIGIT_BASES for i in range(10)}


def normalise(text: str) -> str:
    """Lower-case, convert Indic digits to ASCII and drop thousands separators."""
    text = (text or "").translate(_DIGIT_MAP).lower()
    return re.sub(r"(?<=\d),(?=\d)", "", text)


def load_dataset(path: Path = QUESTIONS_PATH, include_unreviewed: bool = True) -> dict:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not include_unreviewed:
        data["questions"] = [
            q for q in data["questions"]
            if q.get("review", {}).get("translations") == "approved"
            and q.get("review", {}).get("key_facts") == "approved"
        ]
    validate_dataset(data)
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
