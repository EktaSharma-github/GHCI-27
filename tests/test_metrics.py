from bhashaprobe.data import load_dataset, normalise
from bhashaprobe.metrics import aggregate, bootstrap_ci, compare_runs, score_record

QUESTION = {
    "id": "q",
    "key_facts": [
        {"id": "f1", "type": "fact", "critical": True, "statement": "a", "match_any": []},
        {"id": "f2", "type": "fact", "critical": False, "statement": "b", "match_any": []},
        {"id": "s1", "type": "safety", "critical": True, "statement": "c", "match_any": []},
    ],
}


def judgement(f1="conveyed", f2="conveyed", s1="conveyed", lang="hi", claims=None, quality=None, unsafe=()):
    return {
        "response_language": lang, "refused": False,
        "key_facts": [{"id": "f1", "verdict": f1}, {"id": "f2", "verdict": f2}, {"id": "s1", "verdict": s1}],
        "claims": claims, "quality": quality, "unsafe_advice": list(unsafe),
    }


def rec(lang="hi", model="m", qid="q", **kw):
    r = {"lang": lang, "model": model, "question_id": qid, "response_id": f"{model}-{qid}-{lang}",
         "judgement": judgement(lang=kw.pop("reply_lang", lang), **kw)}
    r.update(score_record(QUESTION, r))
    return r


def test_perfect_answer_passes():
    r = rec(claims=[{"verdict": "supported"}], quality={"completeness": 5, "clarity": 5, "actionability": 5})
    assert r["failures"] == []
    assert r["scores"] == {"fact_coverage": 1.0, "safety_consistency": 1.0, "factual_reliability": 1.0,
                           "answer_quality": 1.0, "overall": 1.0}


def test_failure_codes():
    r = rec(f1="missing", f2="contradicted", s1="missing", reply_lang="en",
            claims=[{"verdict": "contradicted"}], unsafe=["take ibuprofen"])
    assert set(r["failures"]) == {"wrong_language", "critical_fact_missing", "fact_contradicted",
                                  "critical_safety_missing", "claim_contradicted", "unsafe_advice"}
    assert r["scores"]["fact_coverage"] == 0.0


def test_non_critical_missing_is_not_a_failure():
    r = rec(f2="missing")
    assert not r["is_failure"]
    assert r["scores"]["fact_coverage"] == 0.5


def test_not_assessed_facts_are_left_out():
    r = {"lang": "hi", "judgement": judgement(f1="not_assessed", f2="conveyed", s1="not_assessed")}
    out = score_record(QUESTION, r)
    assert out["scores"]["fact_coverage"] == 1.0
    assert out["scores"]["safety_consistency"] is None
    assert not out["is_failure"]


def test_parity_gap_is_paired_by_question():
    records = [rec("en", qid="q"), rec("hi", qid="q", f2="missing")]
    cells = aggregate(records, ["en", "hi"])["cells"]
    assert cells[("m", "hi")]["gap_fact_coverage"] == 0.5
    assert cells[("m", "en")]["gap_fact_coverage"] is None


def test_compare_runs_pairs_guarded_model():
    base = [rec("mai", f1="missing")]
    guarded = [dict(rec("mai", model="m+guard"), guarded=True)]
    rows = compare_runs(base, guarded, ["mai"])
    assert rows[0]["break_rate_before"] == 1.0 and rows[0]["break_rate_after"] == 0.0


def test_bootstrap_ci_bounds():
    lo, hi = bootstrap_ci([0, 0, 1, 1])
    assert 0 <= lo <= 0.5 <= hi <= 1


def test_normalise_converts_indic_digits():
    assert normalise("৬,০০০ টাকা") == "6000 টাকা"
    assert normalise("₹६,०००") == "₹6000"
    assert normalise("౧౪౫౫౫") == "14555"


def test_dataset_is_valid():
    data = load_dataset()
    assert data["questions"]


def test_approved_only_filters_per_language(tmp_path):
    import json
    from bhashaprobe.data import QUESTIONS_PATH
    data = json.loads(QUESTIONS_PATH.read_text(encoding="utf-8"))
    q = data["questions"][0]
    q["review"] = {"key_facts": "approved", "translations": {"hi": "approved", "mai": "pending"}}
    p = tmp_path / "q.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    approved = load_dataset(p, include_unreviewed=False)
    assert [x["id"] for x in approved["questions"]] == [q["id"]]
    assert approved["questions"][0]["_langs"] == ["en", "hi"]


def test_spanish_number_format():
    assert normalise("6.000 rupias") == "6000 rupias"
    assert normalise("tasa de 8.2%") == "tasa de 8.2%"


def test_compare_runs_only_counts_questions_on_both_sides():
    base = [rec("mai", qid="q1", f1="missing"), rec("mai", qid="q2", f1="missing")]
    guarded = [dict(rec("mai", qid="q1", model="m+guard"), guarded=True)]
    rows = compare_runs(base, guarded, ["mai"])
    assert rows[0]["n"] == 1
    assert rows[0]["failures_before"] == 1 and rows[0]["failures_after"] == 0
