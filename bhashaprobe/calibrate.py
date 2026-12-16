"""Judge calibration against human labels.

1. export_review: writes a blind review sheet (CSV), one row per response and
   key fact, sampled across languages. Model names and the judge's verdicts are
   left out so reviewers are not influenced.
2. Native-speaker reviewers fill in human_verdict (conveyed / contradicted /
   missing) and human_language.
3. calibrate: compares the judge with the humans and reports agreement and
   Cohen's kappa, overall and per language. Publish these with the results.
"""

import csv
import random
from collections import Counter, defaultdict
from pathlib import Path

from .data import LANG_NAMES
from .probe import read_jsonl

REVIEW_COLUMNS = ["item_id", "response_id", "lang", "question_en", "prompt", "response",
                  "fact_id", "fact_type", "fact_statement", "human_verdict", "human_language", "reviewer", "comment"]


def export_review(dataset: dict, run_dir: Path, judge_name: str, per_lang: int, out_path: Path, seed: int = 0) -> int:
    questions = {q["id"]: q for q in dataset["questions"]}
    records = [r for r in read_jsonl(run_dir / "judged.jsonl")
               if r["judge"] == judge_name and not r.get("judge_error") and not r.get("guarded")]
    by_lang = defaultdict(list)
    for r in records:
        by_lang[r["lang"]].append(r)
    rng = random.Random(seed)
    rows = []
    for lang, rs in sorted(by_lang.items()):
        for r in rng.sample(rs, min(per_lang, len(rs))):
            q = questions[r["question_id"]]
            for f in q["key_facts"]:
                rows.append({
                    "item_id": f"{r['response_id']}:{f['id']}", "response_id": r["response_id"],
                    "lang": lang, "question_en": q["text"]["en"], "prompt": r["prompt"],
                    "response": r["text"], "fact_id": f["id"], "fact_type": f["type"],
                    "fact_statement": f["statement"], "human_verdict": "", "human_language": "",
                    "reviewer": "", "comment": "",
                })
    rng.shuffle(rows)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=REVIEW_COLUMNS)
        w.writeheader()
        w.writerows(rows)
    return len(rows)


_NAME_TO_CODE = {name.lower(): code for code, name in LANG_NAMES.items()}


def _lang_code(value: str) -> str:
    """Accepts a code ("hi") or a name ("Hindi") from reviewers."""
    v = (value or "").strip().lower()
    return _NAME_TO_CODE.get(v, v)


def cohens_kappa(pairs) -> float:
    if not pairs:
        return None
    n = len(pairs)
    observed = sum(1 for a, b in pairs if a == b) / n
    ca, cb = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    expected = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / (n * n)
    if expected == 1:
        return 1.0
    return round((observed - expected) / (1 - expected), 4)


def calibrate(run_dir: Path, judge_name: str, labels_path: Path) -> dict:
    judged = {r["response_id"]: r for r in read_jsonl(run_dir / "judged.jsonl")
              if r["judge"] == judge_name and not r.get("judge_error")}
    fact_pairs = defaultdict(list)
    lang_labels = {}  # response_id -> (lang, judge label, human label); one per response
    with open(labels_path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            human = row["human_verdict"].strip().lower()
            r = judged.get(row["response_id"])
            if not human or not r:
                continue
            verdicts = {kf["id"]: kf["verdict"] for kf in r["judgement"]["key_facts"]}
            judge_v = verdicts.get(row["fact_id"])
            if judge_v in (None, "not_assessed"):
                continue
            fact_pairs[row["lang"]].append((judge_v, human))
            hl = _lang_code(row.get("human_language", ""))
            if hl:
                lang_labels[row["response_id"]] = (row["lang"], r["judgement"]["response_language"], hl)

    def summary(pairs):
        if not pairs:
            return {"n": 0, "agreement": None, "kappa": None}
        return {"n": len(pairs), "agreement": round(sum(a == b for a, b in pairs) / len(pairs), 4),
                "kappa": cohens_kappa(pairs)}

    all_facts = [p for ps in fact_pairs.values() for p in ps]
    all_langs = [(j, h) for _, j, h in lang_labels.values()]
    return {
        "judge": judge_name,
        "key_facts": {"overall": summary(all_facts),
                      "by_language": {LANG_NAMES.get(l, l): summary(p) for l, p in sorted(fact_pairs.items())}},
        "reply_language": summary(all_langs),
    }
