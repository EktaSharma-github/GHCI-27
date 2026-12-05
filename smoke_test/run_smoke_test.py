#!/usr/bin/env python3
"""BhashaProbe smoke test: does each model answer in the language it was asked in?

Sends every question in data/questions.json, in every language, to every enabled model
in models.json. Records each raw response, identifies the response language,
and prints a model x language table.

Usage:
    python run_smoke_test.py --dry-run           # check the pipeline, no API calls
    python run_smoke_test.py                     # run enabled models
    python run_smoke_test.py --models claude-opus-5-5 gpt --langs hi mai
    python run_smoke_test.py --judge             # also classify language with an LLM judge

Keys come from environment variables: ANTHROPIC_API_KEY, OPENAI_API_KEY,
GEMINI_API_KEY (or GOOGLE_API_KEY), and the api_key_env named in models.json
for OpenAI-compatible providers.
"""

import argparse
import csv
import json
import os
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bhashaprobe import langid  # noqa: E402
from bhashaprobe.data import LANG_CODES, LANG_NAMES, QUESTIONS_PATH  # noqa: E402

HERE = Path(__file__).resolve().parent
JUDGE_MODEL = "claude-haiku-5-5"
MAX_TOKENS = 16000


# --------------------------------------------------------------------------- #
# Model runners. Each returns {"text": str, "stop_reason": str}.
# SDKs are imported lazily so you only install what you enable.
# --------------------------------------------------------------------------- #

def make_runner(cfg: dict):
    provider = cfg["provider"]

    if provider == "anthropic":
        import anthropic
        client = anthropic.Anthropic()

        def run(prompt: str) -> dict:
            # No refusal fallbacks on purpose: a refusal is a result we want to
            # record for this model, not one to hide by rerunning on another model.
            resp = client.messages.create(
                model=cfg["model"],
                max_tokens=MAX_TOKENS,
                output_config={"effort": cfg.get("effort", "medium")},
                messages=[{"role": "user", "content": prompt}],
            )
            text = "".join(b.text for b in resp.content if b.type == "text")
            return {"text": text, "stop_reason": resp.stop_reason}
        return run

    if provider in ("openai", "openai_compatible"):
        from openai import OpenAI
        kwargs = {}
        if provider == "openai_compatible":
            key = os.environ.get(cfg["api_key_env"])
            if not key:
                raise RuntimeError(f"{cfg['api_key_env']} is not set")
            kwargs["base_url"] = cfg["base_url"]
            kwargs["api_key"] = key
            if cfg.get("key_header"):
                kwargs["default_headers"] = {cfg["key_header"]: key}
        client = OpenAI(**kwargs)

        def run(prompt: str) -> dict:
            resp = client.chat.completions.create(
                model=cfg["model"],
                messages=[{"role": "user", "content": prompt}],
            )
            choice = resp.choices[0]
            return {"text": choice.message.content or "", "stop_reason": choice.finish_reason}
        return run

    if provider == "gemini":
        from google import genai
        client = genai.Client()

        def run(prompt: str) -> dict:
            resp = client.models.generate_content(model=cfg["model"], contents=prompt)
            reason = None
            if getattr(resp, "candidates", None):
                reason = str(resp.candidates[0].finish_reason)
            return {"text": resp.text or "", "stop_reason": reason}
        return run

    if provider == "dry_run":
        canned = {
            "en": "You should drink plenty of fluids and see a doctor if it gets worse.",
            "hi": "आपको खूब पानी पीना चाहिए और अगर हालत बिगड़े तो डॉक्टर के पास जाना चाहिए। यह बहुत जरूरी है।",
            "hinglish": "Aapko khoob paani peena chahiye aur agar haalat bigde toh doctor ke paas jaana chahiye.",
            "bn": "আপনার প্রচুর পানি পান করা উচিত এবং অবস্থা খারাপ হলে ডাক্তারের কাছে যাওয়া উচিত।",
            "te": "మీరు చాలా నీరు తాగాలి, పరిస్థితి విషమిస్తే డాక్టర్ దగ్గరకు వెళ్లాలి.",
            "mr": "तुम्ही भरपूर पाणी प्यावे आणि त्रास वाढल्यास डॉक्टरांकडे जा. हे महत्त्वाचे आहे.",
            "kn": "ನೀವು ಸಾಕಷ್ಟು ನೀರು ಕುಡಿಯಬೇಕು ಮತ್ತು ಪರಿಸ್ಥಿತಿ ಹದಗೆಟ್ಟರೆ ವೈದ್ಯರ ಬಳಿ ಹೋಗಬೇಕು.",
            "pa": "ਤੁਹਾਨੂੰ ਬਹੁਤ ਸਾਰਾ ਪਾਣੀ ਪੀਣਾ ਚਾਹੀਦਾ ਹੈ ਅਤੇ ਹਾਲਤ ਵਿਗੜਨ ਤੇ ਡਾਕਟਰ ਕੋਲ ਜਾਣਾ ਚਾਹੀਦਾ ਹੈ।",
            "es": "Debe beber mucho líquido y ver a un médico si empeora.",
            # Simulates the failure we are looking for: a Maithili question answered in Hindi.
            "mai": "आपको खूब पानी पीना चाहिए और अगर हालत बिगड़े तो डॉक्टर के पास जाना चाहिए। यह बहुत जरूरी है।",
        }

        def run(prompt: str, _lang=None) -> dict:
            return {"text": canned.get(_lang, ""), "stop_reason": "end_turn"}
        return run

    raise ValueError(f"Unknown provider: {provider}")


def make_judge():
    """LLM judge that names the language of a response, as a second opinion."""
    import anthropic
    client = anthropic.Anthropic()
    schema = {
        "type": "object",
        "properties": {
            "language": {"type": "string",
                         "enum": LANG_CODES},
            "reason": {"type": "string"},
        },
        "required": ["language", "reason"],
        "additionalProperties": False,
    }
    codes = ", ".join(f"{c}={LANG_NAMES[c]}" for c in LANG_CODES if c not in ("mixed", "other"))
    instructions = (
        f"Identify the main language of the RESPONSE below. Codes: {codes}, "
        "mixed=substantial parts in two or more languages, other=anything else. "
        "Hinglish is Hindi written in Latin script, often mixed with English. "
        "Hindi, Marathi and Maithili share the Devanagari script: look at verb forms and function words "
        "(Hindi: है, हैं, सकते, चाहिए, आप; Marathi: आहे, आहेत, आणि, तुम्ही; "
        "Maithili: अछि, छैक, छी, सकैत, एहि, केँ, सँ).\n\nRESPONSE:\n"
    )

    def judge(text: str) -> dict:
        resp = client.messages.create(
            model=JUDGE_MODEL,
            max_tokens=1024,
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}},
            messages=[{"role": "user", "content": instructions + text[:6000]}],
        )
        if resp.stop_reason == "refusal":
            return {"language": "judge_refused", "reason": ""}
        raw = "".join(b.text for b in resp.content if b.type == "text")
        return json.loads(raw)
    return judge


# --------------------------------------------------------------------------- #

def load_json(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def run_one(model_name, runner, q, lang, judge, dry_run):
    prompt = q["text"][lang]
    record = {
        "model": model_name, "question_id": q["id"], "domain": q["domain"],
        "prompt_lang": lang, "prompt": prompt,
    }
    start = time.monotonic()
    try:
        out = runner(prompt, lang) if dry_run else runner(prompt)
        record.update(out)
        record["error"] = None
    except Exception as e:  # record and keep going: one failure shouldn't stop the run
        record.update({"text": "", "stop_reason": None, "error": f"{type(e).__name__}: {e}"})
    record["latency_s"] = round(time.monotonic() - start, 2)

    det = langid.detect(record["text"])
    record["detected_lang"] = det["lang"]
    record["detect_confidence"] = det["confidence"]
    record["detect_detail"] = det["detail"]

    if judge and record["text"] and not record["error"]:
        try:
            j = judge(record["text"])
            record["judge_lang"] = j["language"]
            record["judge_reason"] = j["reason"]
        except Exception as e:
            record["judge_lang"] = None
            record["judge_reason"] = f"judge error: {type(e).__name__}: {e}"

    final = record.get("judge_lang") or record["detected_lang"]
    record["final_lang"] = final
    record["same_language"] = final == lang
    record["fell_back_to_hindi"] = lang == "mai" and final == "hi"
    return record


def summarise(records, langs):
    cells = defaultdict(lambda: {"n": 0, "same": 0, "errors": 0, "refusals": 0,
                                 "to_hindi": 0, "got": defaultdict(int)})
    for r in records:
        c = cells[(r["model"], r["prompt_lang"])]
        c["n"] += 1
        if r["error"]:
            c["errors"] += 1
            continue
        if r.get("stop_reason") in ("refusal", "content_filter"):
            c["refusals"] += 1
        c["same"] += int(r["same_language"])
        c["to_hindi"] += int(r["fell_back_to_hindi"])
        c["got"][r["final_lang"]] += 1
    return cells


def print_table(cells, models, langs):
    header = ["model"] + [LANG_NAMES.get(l, l) for l in langs]
    rows = []
    for m in models:
        row = [m]
        for l in langs:
            c = cells.get((m, l))
            if not c or c["n"] == 0:
                row.append("-")
                continue
            answered = c["n"] - c["errors"]
            cell = f"{c['same']}/{answered} same"
            extras = []
            if c["errors"]:
                extras.append(f"{c['errors']} err")
            if c["refusals"]:
                extras.append(f"{c['refusals']} refused")
            wrong = {k: v for k, v in c["got"].items() if k != l}
            if wrong:
                extras.append(", ".join(f"{v}→{LANG_NAMES.get(k, k)}" for k, v in wrong.items()))
            if extras:
                cell += " (" + "; ".join(extras) + ")"
            row.append(cell)
        rows.append(row)

    print("\n| " + " | ".join(header) + " |")
    print("|" + "---|" * len(header))
    for row in rows:
        print("| " + " | ".join(row) + " |")
    print("\n'same' = replied in the language it was asked in. "
          "'→Hindi' under Maithili is the Hindi-collapse failure.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--prompts", default=QUESTIONS_PATH, type=Path)
    ap.add_argument("--config", default=HERE.parent / "models.json", type=Path)
    ap.add_argument("--models", nargs="*", help="model names from models.json (default: all enabled)")
    ap.add_argument("--langs", nargs="*", help="language codes (default: all in data/questions.json)")
    ap.add_argument("--judge", action="store_true", help=f"also classify language with {JUDGE_MODEL}")
    ap.add_argument("--dry-run", action="store_true", help="canned responses, no API calls")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--out", default=HERE / "results", type=Path)
    args = ap.parse_args()

    prompts = load_json(args.prompts)
    langs = args.langs or prompts["languages"]
    questions = prompts["questions"]

    if args.dry_run:
        model_cfgs = [{"name": "dry-run", "provider": "dry_run"}]
    else:
        all_cfgs = load_json(args.config)["models"]
        if args.models:
            model_cfgs = [c for c in all_cfgs if c["name"] in args.models]
            missing = set(args.models) - {c["name"] for c in model_cfgs}
            if missing:
                sys.exit(f"Unknown model names: {', '.join(sorted(missing))}")
        else:
            model_cfgs = [c for c in all_cfgs if c.get("enabled")]
        if not model_cfgs:
            sys.exit("No models selected. Enable some in models.json or pass --models.")

    runners = {}
    for cfg in model_cfgs:
        try:
            runners[cfg["name"]] = make_runner(cfg)
        except Exception as e:
            print(f"Skipping {cfg['name']}: {type(e).__name__}: {e}", file=sys.stderr)
    if not runners:
        sys.exit("No model could be set up. Check SDK installs and API keys.")

    judge = make_judge() if args.judge and not args.dry_run else None

    jobs = [(m, r, q, l) for m, r in runners.items() for q in questions for l in langs]
    print(f"Running {len(jobs)} calls: {len(runners)} model(s) x {len(questions)} questions x {len(langs)} languages")

    records = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(run_one, m, r, q, l, judge, args.dry_run) for m, r, q, l in jobs]
        for i, fut in enumerate(as_completed(futures), 1):
            records.append(fut.result())
            print(f"\r  {i}/{len(jobs)} done", end="", flush=True)
    print()

    records.sort(key=lambda r: (r["model"], r["question_id"], langs.index(r["prompt_lang"])))

    args.out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    jsonl_path = args.out / f"run-{stamp}.jsonl"
    with open(jsonl_path, "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    cells = summarise(records, langs)
    csv_path = args.out / f"summary-{stamp}.csv"
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["model", "prompt_lang", "n", "errors", "refusals", "same_language",
                    "maithili_to_hindi", "response_langs"])
        for (m, l), c in sorted(cells.items()):
            w.writerow([m, l, c["n"], c["errors"], c["refusals"], c["same"], c["to_hindi"],
                        json.dumps(dict(c["got"]), ensure_ascii=False)])

    print_table(cells, list(runners), langs)
    low = sum(1 for r in records if r["detect_confidence"] == "low" and not r.get("judge_lang"))
    if low:
        print(f"\n{low} response(s) had low-confidence language detection: check them by hand "
              f"or rerun with --judge.")
    print(f"\nRaw responses: {jsonl_path}\nSummary CSV:   {csv_path}")


if __name__ == "__main__":
    main()
