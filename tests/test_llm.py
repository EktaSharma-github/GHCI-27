import json
from types import SimpleNamespace

import pytest

from bhashaprobe.judge import JUDGE_SCHEMA
from bhashaprobe.llm import (StructuredLLM, model_family, parse_json, resolve_spec, schema_errors,
                             with_backoff)

GOOD = {"response_language": "hi", "refused": False,
        "key_facts": [{"id": "f1", "verdict": "conveyed", "quote": "6000", "note": ""}],
        "claims": [], "unsafe_advice": [],
        "quality": {"completeness": 4, "clarity": 5, "actionability": 3}, "summary_en": "ok"}


def test_schema_errors():
    assert schema_errors(GOOD, JUDGE_SCHEMA) == []
    bad = dict(GOOD, response_language="xx", quality={"completeness": 9, "clarity": 5})
    errs = schema_errors(bad, JUDGE_SCHEMA)
    assert any("response_language" in e for e in errs)
    assert any("completeness" in e for e in errs)
    assert any("actionability" in e for e in errs)
    assert schema_errors(dict(GOOD, refused="no"), JUDGE_SCHEMA)


def test_parse_json_handles_fences_and_chatter():
    assert parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json('Sure! {"a": 1} Hope this helps.') == {"a": 1}


def test_backoff_retries_rate_limits_only():
    calls = []

    class RateLimited(Exception):
        status_code = 429

    def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise RateLimited("slow down")
        return "ok"
    assert with_backoff(flaky, sleep=lambda s: None) == "ok" and len(calls) == 3
    with pytest.raises(ValueError):
        with_backoff(lambda: (_ for _ in ()).throw(ValueError("bad")), sleep=lambda s: None)


def test_resolve_spec_and_families():
    cfg = resolve_spec("mistral-judge")
    assert cfg["provider"] == "openai_compatible" and model_family(cfg) == "mistral"
    assert resolve_spec("claude-opus-5-5")["provider"] == "anthropic"
    assert model_family(resolve_spec("gemini-judge")) == model_family(resolve_spec("gemini"))
    with pytest.raises(ValueError):
        resolve_spec("no-such-model")


class FakeChat:
    def __init__(self, replies):
        self.replies, self.prompts = list(replies), []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **kw):
        self.prompts.append(kw["messages"][-1]["content"])
        msg = SimpleNamespace(content=self.replies.pop(0))
        return SimpleNamespace(choices=[SimpleNamespace(message=msg, finish_reason="stop")])


def test_openai_compatible_judge_retries_once_on_bad_json(monkeypatch):
    monkeypatch.setenv("MISTRAL_API_KEY", "dummy")
    llm = StructuredLLM("mistral-judge")
    llm._client = FakeChat(['{"response_language": "hi"}', json.dumps(GOOD)])
    assert llm.call("judge this", JUDGE_SCHEMA) == GOOD
    assert "did not fit the schema" in llm._client.prompts[1]
    assert "JSON Schema" in llm._client.prompts[0]


def test_openai_compatible_judge_gives_up_after_retry(monkeypatch):
    monkeypatch.setenv("MISTRAL_API_KEY", "dummy")
    llm = StructuredLLM("mistral-judge")
    llm._client = FakeChat(["not json", '{"response_language": "hi"}'])
    with pytest.raises(RuntimeError, match="did not fit"):
        llm.call("judge this", JUDGE_SCHEMA)


def test_llm_judge_uses_free_default(monkeypatch):
    from bhashaprobe.judge import LLMJudge
    monkeypatch.setenv("GEMINI_API_KEY", "dummy")
    j = LLMJudge()
    assert j.family == "google" and j.name == "llm:gemini-flash-lite-latest"
    j.llm._client = FakeChat([json.dumps(GOOD)])
    q = {"id": "q", "evidence": [], "text": {"en": "?"}, "key_facts": [
        {"id": "f1", "type": "fact", "critical": True, "statement": "s", "match_any": []},
        {"id": "f2", "type": "fact", "critical": False, "statement": "t", "match_any": []}]}
    monkeypatch.setattr("bhashaprobe.judge.build_judge_prompt", lambda q, r: "prompt")
    out = j.judge(q, {"text": "उत्तर", "lang": "hi"})
    assert [f["verdict"] for f in out["key_facts"]] == ["conveyed", "missing"]


def test_self_judged_models_flags_same_family(tmp_path):
    from bhashaprobe.cli import self_judged_models
    from bhashaprobe.probe import write_jsonl
    write_jsonl(tmp_path / "responses.jsonl", [{"model": "gemini"}, {"model": "gemini+guard"}, {"model": "sarvam"}])
    assert self_judged_models(tmp_path, SimpleNamespace(family="google")) == ["gemini"]
    assert self_judged_models(tmp_path, SimpleNamespace(family="mistral")) == []


def test_script_detector_overrides_judge_on_script(monkeypatch):
    from bhashaprobe.judge import LLMJudge
    monkeypatch.setenv("GEMINI_API_KEY", "dummy")
    monkeypatch.setattr("bhashaprobe.judge.build_judge_prompt", lambda q, r: "prompt")
    q = {"id": "q", "evidence": [], "text": {"en": "?"}, "key_facts": [
        {"id": "f1", "type": "fact", "critical": True, "statement": "s", "match_any": []}]}
    hindi = "पीएम किसान योजना में किसानों को हर साल छह हजार रुपये मिलते हैं और यह पैसा सीधे बैंक खाते में आता है।"
    j = LLMJudge()
    j.llm._client = FakeChat([json.dumps(dict(GOOD, response_language="hinglish"))])
    out = j.judge(q, {"text": hindi, "lang": "hinglish"})
    assert out["response_language"] == "hi" and out["response_language_judge"] == "hinglish"
    # same script (Hindi vs Maithili): the judge's call stands
    j.llm._client = FakeChat([json.dumps(dict(GOOD, response_language="mai"))])
    assert j.judge(q, {"text": hindi, "lang": "mai"})["response_language"] == "mai"
