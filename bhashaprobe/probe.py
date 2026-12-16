"""Probe: send every question, in every language, to every model.

Responses are appended to <run_dir>/responses.jsonl. Each record has a stable
response_id, so a rerun skips calls that already succeeded (resumable and cheap
to repeat) and every later score can be traced back to the exact response.
"""

import hashlib
import json
import threading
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


def append_jsonl(path: Path, record) -> None:
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


class CircuitBreaker:
    """Stops calling a model after several failures in a row (a daily limit ran out,
    or the service is down). Its remaining calls are recorded as errors, so rerunning
    the same command later picks them up."""

    def __init__(self, name: str, progress=print, limit: int = 5):
        self.name, self.progress, self.limit = name, progress, limit
        self.failures, self.open = 0, False
        self.lock = threading.Lock()

    def skip_record(self, job, guard):
        if not self.open:
            return None
        rid, name, cfg, _runner, q, lang, prompt = job
        return {"response_id": rid, "model": name, "model_id": cfg.get("model"), "provider": cfg["provider"],
                "question_id": q["id"], "domain": q["domain"], "lang": lang, "prompt": prompt,
                "guarded": guard, "text": "", "stop_reason": None,
                "error": f"skipped: {self.name} failed {self.limit} times in a row", "latency_s": 0}

    def track(self, rec):
        with self.lock:
            if rec.get("error"):
                self.failures += 1
                if self.failures >= self.limit and not self.open:
                    self.open = True
                    self.progress(f"  {self.name}: {self.limit} failures in a row, skipping the rest for now "
                                  f"(last error: {rec['error'][:150]})")
            else:
                self.failures = 0
        return rec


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

    # Each model gets its own lane, so a slow or failing model doesn't hold up the
    # others. Results are appended as they arrive, so an interrupted run loses nothing.
    lanes = {}
    for j in jobs:
        lanes.setdefault(j[1], []).append(j)
    lock = threading.Lock()
    counter = [0]
    out_path.parent.mkdir(parents=True, exist_ok=True)

    def run_lane(name, lane_jobs):
        breaker = CircuitBreaker(name, progress)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(lambda j: breaker.skip_record(j, guard) or breaker.track(call(j)), j)
                       for j in lane_jobs]
            for fut in as_completed(futures):
                rec = fut.result()
                with lock:
                    existing[rec["response_id"]] = rec
                    append_jsonl(out_path, rec)
                    counter[0] += 1
                    if counter[0] % 10 == 0 or counter[0] == len(jobs):
                        progress(f"  {counter[0]}/{len(jobs)}")

    with ThreadPoolExecutor(max_workers=max(1, len(lanes))) as lane_pool:
        for f in [lane_pool.submit(run_lane, n, js) for n, js in lanes.items()]:
            f.result()

    records = sorted(existing.values(), key=lambda r: (r["model"], r["question_id"], r["lang"]))
    write_jsonl(out_path, records)
    errors = sum(1 for r in records if r.get("error"))
    if errors:
        progress(f"  {errors} call(s) failed; rerun the same command to retry them")
    return records
