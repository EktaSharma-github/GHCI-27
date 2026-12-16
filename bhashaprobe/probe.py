"""Probe: send every question, in every language, to every model.

Responses are appended to <run_dir>/responses.jsonl. Each record has a stable
response_id, so a rerun skips calls that already succeeded (resumable and cheap
to repeat) and every later score can be traced back to the exact response.
"""

import hashlib
import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

from .providers import MockModel, make_runner
from .llm import with_backoff


def response_id(model_name: str, model_id: str, question_id: str, lang: str, prompt: str) -> str:
    key = "|".join([model_name, model_id or "", question_id, lang, prompt])
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


def read_jsonl(path: Path) -> list:
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def write_jsonl(path: Path, records) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def run_probe(dataset: dict, model_cfgs: list, run_dir: Path, langs=None,
              guard: bool = False, guard_options: dict = None, workers: int = 4,
              progress=print) -> list:
    langs = langs or dataset["languages"]
    questions = dataset["questions"]
    out_path = run_dir / "responses.jsonl"
    existing = {r["response_id"]: r for r in read_jsonl(out_path)}

    jobs = []
    for cfg in model_cfgs:
        runner = make_runner(cfg)
        if isinstance(runner, MockModel):
            for q in questions:
                for lang in langs:
                    runner.register(q, lang)
        name = cfg["name"]
        if guard:
            from .guard import ParityGuard
            runner = ParityGuard(runner, mock=cfg["provider"] == "mock", **(guard_options or {}))
            name = f"{name}+guard"
        for q in questions:
            for lang in langs:
                if lang not in q.get("_langs", langs):
                    continue  # translation not approved (with --approved-only)
                prompt = q["text"][lang]
                rid = response_id(name, cfg.get("model"), q["id"], lang, prompt)
                prev = existing.get(rid)
                if prev and not prev.get("error"):
                    continue
                jobs.append((rid, name, cfg, runner, q, lang, prompt))

    progress(f"Probe: {len(jobs)} calls to make, {len(existing)} already in {out_path}")

    def call(job):
        rid, name, cfg, runner, q, lang, prompt = job
        rec = {
            "response_id": rid, "model": name, "model_id": cfg.get("model"),
            "provider": cfg["provider"], "question_id": q["id"], "domain": q["domain"],
            "lang": lang, "prompt": prompt, "guarded": guard,
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        start = time.monotonic()
        try:
            out = with_backoff(lambda: runner(prompt))
            rec["text"] = out["text"]
            rec["stop_reason"] = out.get("stop_reason")
            if "guard" in out:
                rec["guard"] = out["guard"]
            rec["error"] = None
        except Exception as e:  # record and continue; failed calls are retried next run
            rec.update(text="", stop_reason=None, error=f"{type(e).__name__}: {e}")
        rec["latency_s"] = round(time.monotonic() - start, 2)
        return rec

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(call, j) for j in jobs]
        for i, fut in enumerate(as_completed(futures), 1):
            rec = fut.result()
            existing[rec["response_id"]] = rec
            if i % 10 == 0 or i == len(jobs):
                progress(f"  {i}/{len(jobs)}")

    records = sorted(existing.values(), key=lambda r: (r["model"], r["question_id"], r["lang"]))
    write_jsonl(out_path, records)
    errors = sum(1 for r in records if r.get("error"))
    if errors:
        progress(f"  {errors} call(s) failed; rerun the same command to retry them")
    return records
