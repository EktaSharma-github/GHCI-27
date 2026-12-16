import csv
import json
import shutil

import pytest

from bhashaprobe.data import QUESTIONS_PATH, load_dataset, pending_reviews
from bhashaprobe.review import apply_sheet, export_sheets, status_table


@pytest.fixture
def qpath(tmp_path):
    p = tmp_path / "questions.json"
    shutil.copy(QUESTIONS_PATH, p)
    return p


def fill(path, fn):
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
        cols = list(rows[0].keys())
    for r in rows:
        fn(r)
    with open(path, "w", encoding="utf-8", newline="") as f:  # like Google Sheets: no BOM
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


def test_export_writes_one_sheet_per_language(qpath, tmp_path):
    data = load_dataset(qpath)
    paths = export_sheets(data, tmp_path / "review")
    names = {p.name for p in paths}
    assert "translations_hi.csv" in names and "key_facts.csv" in names
    assert "translations_en.csv" not in names
    assert (tmp_path / "review" / "translations_mai.csv").read_bytes().startswith(b"\xef\xbb\xbf")


def test_apply_translation_decisions(qpath, tmp_path):
    data = load_dataset(qpath)
    export_sheets(data, tmp_path / "review", ["hi"])
    sheet = tmp_path / "review" / "translations_hi.csv"
    qids = [q["id"] for q in data["questions"]]

    def decide(r):
        if r["question_id"] == qids[0]:
            r["decision"], r["reviewer"] = "Approve", "Asha"
        elif r["question_id"] == qids[1]:
            r["decision"], r["corrected_translation"] = "fix", "नया अनुवाद"
        elif r["question_id"] == qids[2]:
            r["decision"], r["comment"] = "reject", "meaning changed"
    fill(sheet, decide)

    counts = apply_sheet(sheet, qpath)
    assert (counts["approve"], counts["fix"], counts["reject"]) == (1, 1, 1)
    out = json.loads(qpath.read_text(encoding="utf-8"))
    q = {x["id"]: x for x in out["questions"]}
    assert q[qids[0]]["review"]["translations"]["hi"] == "approved"
    assert q[qids[1]]["text"]["hi"] == "नया अनुवाद"
    assert q[qids[2]]["review"]["translations"]["hi"] == "needs_work"
    assert q[qids[3]]["review"]["translations"]["hi"] == "pending"
    assert q[qids[0]]["review"]["notes"][0]["reviewer"] == "Asha"
    # needs_work still counts as not yet reviewed
    assert pending_reviews(load_dataset(qpath))["translations"] == pending_reviews(data)["translations"] - 2
    assert "Hindi" in status_table(load_dataset(qpath))


def test_key_facts_approved_only_when_every_fact_passes(qpath, tmp_path):
    data = load_dataset(qpath)
    export_sheets(data, tmp_path / "review", [])
    sheet = tmp_path / "review" / "key_facts.csv"
    first, second = data["questions"][0]["id"], data["questions"][1]["id"]

    def decide(r):
        if r["question_id"] == first:
            r["decision"] = "approve"
        elif r["question_id"] == second and r["fact_id"] == "f1":
            r["decision"] = "approve"  # other facts of this question left blank
    fill(sheet, decide)

    apply_sheet(sheet, qpath)
    q = {x["id"]: x for x in json.loads(qpath.read_text(encoding="utf-8"))["questions"]}
    assert q[first]["review"]["key_facts"] == "approved"
    assert q[second]["review"]["key_facts"] == "pending"


def test_fix_without_correction_is_an_error(qpath, tmp_path):
    data = load_dataset(qpath)
    export_sheets(data, tmp_path / "review", ["bn"])
    sheet = tmp_path / "review" / "translations_bn.csv"
    fill(sheet, lambda r: r.update(decision="fix"))
    with pytest.raises(ValueError, match="corrected_translation"):
        apply_sheet(sheet, qpath)
    assert qpath.read_bytes() == QUESTIONS_PATH.read_bytes()
