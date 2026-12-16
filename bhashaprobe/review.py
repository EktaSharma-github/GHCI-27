"""Review sheets for volunteers who don't use code.

Translation review (one sheet per language, for a native speaker):
    python -m bhashaprobe review-sheets            -> data/review/translations_<lang>.csv
Key-fact review (one sheet, for a team member checking official sources):
    the same command                               -> data/review/key_facts.csv

Reviewers open the CSV in Google Sheets or Excel, fill in the decision columns and
send it back. Then:
    python -m bhashaprobe apply-review data/review/translations_hi.csv
applies their decisions to data/questions.json. Rows left blank change nothing.

CSV files are written with a byte-order mark so that Excel shows Indian scripts
correctly; files saved from Google Sheets (no mark) are read just as well.
"""

import csv
import json
from pathlib import Path

from .data import BASELINE_LANG, LANG_NAMES, QUESTIONS_PATH, facts_approved, translation_status

REVIEW_DIR = QUESTIONS_PATH.parent / "review"

TRANSLATION_COLUMNS = ["sheet", "lang", "question_id", "english_question", "translation", "current_status",
                       "decision", "corrected_translation", "comment", "reviewer"]
FACT_COLUMNS = ["sheet", "question_id", "english_question", "evidence", "fact_id", "type", "critical",
                "statement", "current_status", "decision", "corrected_statement", "source_checked", "comment",
                "reviewer"]

DECISIONS = {
    "approve": "approve", "approved": "approve", "ok": "approve", "yes": "approve",
    "fix": "fix", "fixed": "fix", "corrected": "fix",
    "reject": "reject", "rejected": "reject", "no": "reject", "redo": "reject",
}


def _write(path: Path, columns, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=columns)
        w.writeheader()
        w.writerows(rows)


def _read(path: Path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def export_sheets(dataset: dict, out_dir: Path = REVIEW_DIR, langs=None) -> list:
    """Writes one translation sheet per language and one key-fact sheet. Returns the paths."""
    langs = [l for l in (langs or dataset["languages"]) if l != BASELINE_LANG]
    paths = []
    for lang in langs:
        rows = [{
            "sheet": "translations", "lang": lang, "question_id": q["id"],
            "english_question": q["text"][BASELINE_LANG], "translation": q["text"].get(lang, ""),
            "current_status": translation_status(q, lang),
            "decision": "", "corrected_translation": "", "comment": "", "reviewer": "",
        } for q in dataset["questions"] if lang in q["text"]]
        path = out_dir / f"translations_{lang}.csv"
        _write(path, TRANSLATION_COLUMNS, rows)
        paths.append(path)
    rows = []
    for q in dataset["questions"]:
        status = "approved" if facts_approved(q) else q.get("review", {}).get("key_facts", "pending")
        for f in q["key_facts"]:
            rows.append({
                "sheet": "key_facts", "question_id": q["id"], "english_question": q["text"][BASELINE_LANG],
                "evidence": ", ".join(q.get("evidence", [])), "fact_id": f["id"], "type": f["type"],
                "critical": "yes" if f.get("critical") else "no", "statement": f["statement"],
                "current_status": status, "decision": "", "corrected_statement": "",
                "source_checked": "", "comment": "", "reviewer": "",
            })
    path = out_dir / "key_facts.csv"
    _write(path, FACT_COLUMNS, rows)
    paths.append(path)
    return paths


def _decision(row) -> str:
    d = (row.get("decision") or "").strip().lower()
    if not d:
        return ""
    if d not in DECISIONS:
        raise ValueError(f"{row.get('question_id')}: unknown decision {d!r}; use approve, fix or reject")
    return DECISIONS[d]


def _note(q, key, row, decision):
    notes = q.setdefault("review", {}).setdefault("notes", [])
    note = {"on": key, "decision": decision}
    for field in ("reviewer", "comment", "source_checked"):
        if (row.get(field) or "").strip():
            note[field] = row[field].strip()
    notes.append(note)


def apply_sheet(sheet_path: Path, questions_path: Path = QUESTIONS_PATH) -> dict:
    """Applies one filled-in sheet to the questions file. Returns counts of what changed."""
    rows = _read(sheet_path)
    if not rows:
        return {}
    data = json.loads(questions_path.read_text(encoding="utf-8"))
    questions = {q["id"]: q for q in data["questions"]}
    kind = rows[0].get("sheet")
    counts = {"approve": 0, "fix": 0, "reject": 0, "blank": 0, "warnings": []}

    if kind == "translations":
        for row in rows:
            q, lang, d = questions.get(row["question_id"]), row["lang"], _decision(row)
            if q is None:
                counts["warnings"].append(f"{row['question_id']}: not in the questions file, skipped")
                continue
            if not d:
                counts["blank"] += 1
                continue
            review = q.setdefault("review", {})
            if not isinstance(review.get("translations"), dict):
                review["translations"] = {l: review.get("translations", "pending")
                                          for l in data["languages"] if l != BASELINE_LANG}
            if d == "fix":
                new = (row.get("corrected_translation") or "").strip()
                if not new:
                    raise ValueError(f"{q['id']} ({lang}): decision is 'fix' but corrected_translation is empty")
                q["text"][lang] = new
            review["translations"][lang] = "needs_work" if d == "reject" else "approved"
            _note(q, f"translation:{lang}", row, d)
            counts[d] += 1

    elif kind == "key_facts":
        by_q = {}
        for row in rows:
            by_q.setdefault(row["question_id"], []).append(row)
        for qid, qrows in by_q.items():
            q = questions.get(qid)
            if q is None:
                counts["warnings"].append(f"{qid}: not in the questions file, skipped")
                continue
            facts = {f["id"]: f for f in q["key_facts"]}
            decisions = []
            for row in qrows:
                d = _decision(row)
                decisions.append(d)
                if not d:
                    counts["blank"] += 1
                    continue
                if d == "fix":
                    new = (row.get("corrected_statement") or "").strip()
                    if not new:
                        raise ValueError(f"{qid}/{row['fact_id']}: decision is 'fix' but corrected_statement is empty")
                    facts[row["fact_id"]]["statement"] = new
                    if facts[row["fact_id"]].get("match_any"):
                        counts["warnings"].append(
                            f"{qid}/{row['fact_id']}: statement changed; check its match_any markers "
                            f"(used by the lexical judge) still fit")
                _note(q, f"key_fact:{row['fact_id']}", row, d)
                counts[d] += 1
            review = q.setdefault("review", {})
            if "reject" in decisions:
                review["key_facts"] = "needs_work"
            elif all(d in ("approve", "fix") for d in decisions) and len(qrows) == len(facts):
                review["key_facts"] = "approved"
    else:
        raise ValueError(f"{sheet_path}: not a review sheet (the 'sheet' column must be translations or key_facts)")

    questions_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return counts


def status_table(dataset: dict) -> str:
    """Plain-text progress table: approved translations per language, and key-fact sets."""
    qs = dataset["questions"]
    lines = [f"{'Language':<22}Approved  Needs work  Pending"]
    for lang in dataset["languages"]:
        if lang == BASELINE_LANG:
            continue
        st = [translation_status(q, lang) for q in qs]
        lines.append(f"{LANG_NAMES.get(lang, lang):<22}{st.count('approved'):>5}/{len(qs):<4}"
                     f"{st.count('needs_work'):>8}  {st.count('pending'):>7}")
    approved = sum(1 for q in qs if facts_approved(q))
    lines.append(f"{'Key facts':<22}{approved:>5}/{len(qs):<4}")
    return "\n".join(lines)
