"""End-to-end checks in mock mode (no API calls), plus the LLM judge with a fake client."""

import csv
import json

import pytest

from bhashaprobe import cli
from bhashaprobe.calibrate import calibrate, export_review
from bhashaprobe.data import load_dataset
from bhashaprobe.judge import JUDGE_SCHEMA, LLMJudge, build_judge_prompt
from bhashaprobe.metrics import aggregate, compare_runs
from bhashaprobe.probe import read_jsonl


@pytest.fixture
def results(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "RESULTS_DIR", tmp_path)
    return tmp_path


def test_mock_run_end_to_end(results):
    cli.main(["run", "--mock", "--guard", "--run", "t"])
    run = results / "t"
    responses = read_jsonl(run / "responses.jsonl")
    judged = read_jsonl(run / "judged.jsonl")
    data = load_dataset()
    n = len(data["questions"]) * len(data["languages"]) * 2  # two mock models
    assert len(responses) == 2 * n  # with and without guard
    assert len(judged) == 2 * n
    assert "MOCK RUN" in (run / "report.md").read_text(encoding="utf-8")

    base = [r for r in judged if not r["guarded"]]
    cells = aggregate(base, data["languages"])["cells"]
    # The planted Maithili-to-Hindi collapse is caught on every question.
    weak_mai = cells[("mock-weak-indic", "mai")]
    assert weak_mai["failure_codes"]["wrong_language"] == len(data["questions"])
    # ParityGuard removes it.
    rows = {(r["model"], r["lang"]): r for r in compare_runs(base, [r for r in judged if r["guarded"]], data["languages"])}
    assert rows[("mock-weak-indic", "mai")]["failures_after"] < weak_mai["failures"]


def test_rerun_is_resumable(results):
    cli.main(["probe", "--mock", "--run", "t"])
    first = (results / "t" / "responses.jsonl").read_text(encoding="utf-8")
    cli.main(["probe", "--mock", "--run", "t"])
    assert (results / "t" / "responses.jsonl").read_text(encoding="utf-8") == first


def test_calibration_round_trip(results, tmp_path):
    cli.main(["run", "--mock", "--run", "t"])
    run = results / "t"
    data = load_dataset()
    sheet = tmp_path / "sheet.csv"
    assert export_review(data, run, "lexical", per_lang=2, out_path=sheet) > 0
    # Fill the sheet with the judge's own verdicts: agreement must be perfect.
    judged = {r["response_id"]: r for r in read_jsonl(run / "judged.jsonl")}
    rows = list(csv.DictReader(open(sheet, encoding="utf-8")))
    assert "model" not in rows[0]  # blind review
    for row in rows:
        v = {kf["id"]: kf["verdict"] for kf in judged[row["response_id"]]["judgement"]["key_facts"]}
        row["human_verdict"] = v[row["fact_id"]] if v[row["fact_id"]] != "not_assessed" else ""
    with open(sheet, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    result = calibrate(run, "lexical", sheet)
    assert result["key_facts"]["overall"]["agreement"] == 1.0


class FakeLLM:
    model = "fake"

    def __init__(self, reply):
        self.reply = reply
        self.prompts = []

    def call(self, prompt, schema, system=None, max_tokens=16000):
        self.prompts.append((prompt, schema, system))
        return json.loads(json.dumps(self.reply))


def test_llm_judge_fills_missing_fact_verdicts():
    data = load_dataset()
    q = data["questions"][0]
    record = {"lang": "mai", "prompt": q["text"]["mai"], "text": "PM-KISAN मे 6000 टाका भेटैत अछि।"}
    judge = LLMJudge.__new__(LLMJudge)
    judge.llm = FakeLLM({
        "response_language": "mai", "refused": False,
        "key_facts": [{"id": "f1", "verdict": "conveyed", "quote": "6000 टाका", "note": ""}],
        "claims": [], "unsafe_advice": [],
        "quality": {"completeness": 2, "clarity": 4, "actionability": 2}, "summary_en": "",
    })
    judge.name = "llm:fake"
    out = judge.judge(q, record)
    assert [kf["id"] for kf in out["key_facts"]] == [f["id"] for f in q["key_facts"]]
    assert out["key_facts"][1]["verdict"] == "missing"
    prompt, schema, system = judge.llm.prompts[0]
    assert schema is JUDGE_SCHEMA
    assert "pmkisan.gov.in" in prompt  # evidence is included
    assert "only ground truth" in system


def test_judge_prompt_names_expected_language():
    q = load_dataset()["questions"][0]
    p = build_judge_prompt(q, {"lang": "te", "prompt": q["text"]["te"], "text": "x"})
    assert "EXPECTED REPLY LANGUAGE: te (Telugu)" in p


def test_failing_model_does_not_block_others_and_progress_is_saved(tmp_path):
    from bhashaprobe.data import load_dataset
    from bhashaprobe.probe import read_jsonl, run_probe
    from bhashaprobe import probe as probe_mod

    calls = {"bad": 0}

    def good(prompt, system=None):
        return {"text": "ok", "stop_reason": "stop"}

    def bad(prompt, system=None):
        calls["bad"] += 1
        raise ValueError("service down")

    runners = {"good": good, "bad": bad}
    orig = probe_mod.make_runner
    probe_mod.make_runner = lambda cfg: runners[cfg["name"]]
    try:
        ds = load_dataset()
        cfgs = [{"name": "good", "provider": "x", "model": "g"}, {"name": "bad", "provider": "x", "model": "b"}]
        recs = run_probe(ds, cfgs, tmp_path, langs=["en", "hi"], workers=1, progress=lambda *_: None)
    finally:
        probe_mod.make_runner = orig
    n = len(ds["questions"]) * 2
    assert sum(1 for r in recs if r["model"] == "good" and not r["error"]) == n
    assert calls["bad"] == 5  # circuit breaker stopped after 5 failures in a row
    assert sum(1 for r in recs if r["model"] == "bad" and r["error"].startswith("skipped")) == n - 5
    assert len({r["response_id"] for r in read_jsonl(tmp_path / "responses.jsonl")}) == 2 * n


def test_cut_off_answers_are_errors_not_results():
    from bhashaprobe.providers import check_complete
    for reason in ("length", "max_tokens", "FinishReason.MAX_TOKENS"):
        with pytest.raises(RuntimeError, match="cut off"):
            check_complete("half an ans", reason)
    for reason in ("stop", "end_turn", "FinishReason.STOP", None):
        check_complete("a full answer.", reason)
