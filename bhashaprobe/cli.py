"""Command line: python -m bhashaprobe <command> ...

  run             probe + judge + report in one go (add --mock to try it without API keys)
  probe           send the test set to models
  judge           verify responses against evidence
  report          write the Parity Scorecard (report.md)
  generate        draft new questions from evidence files
  export-review   write a blind CSV for human reviewers
  calibrate       compare judge verdicts with human labels
"""

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from .data import QUESTIONS_PATH, ROOT, list_evidence, load_dataset
from .probe import read_jsonl

RESULTS_DIR = ROOT / "results"


def run_dir_for(name: str) -> Path:
    return RESULTS_DIR / name


def write_meta(run_dir: Path, **fields):
    path = run_dir / "run.json"
    meta = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    meta.update(fields)
    run_dir.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")


def dataset_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def cmd_probe(args):
    from .probe import run_probe
    from .providers import load_model_configs
    dataset = load_dataset(args.dataset, include_unreviewed=not args.approved_only)
    if not dataset["questions"]:
        sys.exit("No questions selected (with --approved-only, approve some in the dataset first).")
    cfgs = load_model_configs(names=args.models, mock=args.mock)
    if not cfgs:
        sys.exit("No models selected. Enable some in models.json or pass --models.")
    run_dir = run_dir_for(args.run)
    write_meta(run_dir, run=args.run, mock=args.mock, dataset=str(args.dataset),
               dataset_sha256=dataset_hash(args.dataset), languages=args.langs or dataset["languages"],
               updated=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    run_probe(dataset, cfgs, run_dir, langs=args.langs, workers=args.workers)
    if args.guard:
        run_probe(dataset, cfgs, run_dir, langs=args.langs, guard=True,
                  guard_options={"check_model": args.guard_model} if args.guard_model else None,
                  workers=args.workers)


def default_judge_kind(args):
    if args.judge:
        return args.judge
    meta_path = run_dir_for(args.run) / "run.json"
    mock = json.loads(meta_path.read_text())["mock"] if meta_path.exists() else False
    return "lexical" if mock or getattr(args, "mock", False) else "llm"


def self_judged_models(run_dir: Path, judge) -> list:
    """Tested models from the same family as the judge (self-preference risk)."""
    family = getattr(judge, "family", None)
    if not family:
        return []
    from .llm import load_llm_configs, model_family
    cfgs = load_llm_configs()
    tested = {r["model"].removesuffix("+guard") for r in read_jsonl(run_dir / "responses.jsonl")}
    return sorted(m for m in tested if m in cfgs and model_family(cfgs[m]) == family)


def cmd_judge(args):
    from .judge import make_judge, run_judge
    dataset = load_dataset(args.dataset)
    judge = make_judge(default_judge_kind(args), args.judge_model)
    overlap = self_judged_models(run_dir_for(args.run), judge)
    if overlap:
        print(f"Warning: the judge ({judge.name}) is from the same family as {', '.join(overlap)}. "
              f"A model may favour its own family's answers: report these results with care, or "
              f"judge them again with a second judge (--judge-model).")
    write_meta(run_dir_for(args.run), judge=judge.name, self_judged_models=overlap)
    run_judge(dataset, run_dir_for(args.run), judge, workers=args.workers)


def cmd_report(args):
    from .report import write_report
    dataset = load_dataset(args.dataset)
    run_dir = run_dir_for(args.run)
    records = read_jsonl(run_dir / "judged.jsonl")
    if not records:
        sys.exit(f"No judged responses in {run_dir}. Run the judge step first.")
    judge_name = args.judge_name or json.loads((run_dir / "run.json").read_text()).get("judge") or records[0]["judge"]
    path = write_report(dataset, records, run_dir, judge_name)
    print(f"Scorecard: {path}")


def cmd_run(args):
    cmd_probe(args)
    cmd_judge(args)
    args.judge_name = None
    cmd_report(args)
    print(f"Dashboard: streamlit run dashboard/app.py -- --run {args.run}")


def cmd_generate(args):
    from .generate import run_generate
    evidence = args.evidence or list_evidence()
    langs = args.langs or load_dataset()["languages"]
    run_generate(evidence, langs, args.n, Path(args.out), styles=args.styles, model=args.model)


def cmd_export_review(args):
    from .calibrate import export_review
    dataset = load_dataset(args.dataset)
    run_dir = run_dir_for(args.run)
    judge_name = args.judge_name or json.loads((run_dir / "run.json").read_text())["judge"]
    n = export_review(dataset, run_dir, judge_name, args.per_lang, Path(args.out))
    print(f"Wrote {n} review rows to {args.out}")


def cmd_calibrate(args):
    from .calibrate import calibrate
    run_dir = run_dir_for(args.run)
    judge_name = args.judge_name or json.loads((run_dir / "run.json").read_text())["judge"]
    result = calibrate(run_dir, judge_name, Path(args.labels))
    out = run_dir / "calibration.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print(f"Saved to {out}")


def cmd_review_sheets(args):
    from .review import export_sheets, status_table
    dataset = load_dataset(args.dataset)
    for path in export_sheets(dataset, Path(args.out_dir), args.langs):
        print(f"Wrote {path}")
    print()
    print(status_table(dataset))


def cmd_apply_review(args):
    from .review import apply_sheet, status_table
    for sheet in args.sheets:
        c = apply_sheet(Path(sheet), args.dataset)
        print(f"{sheet}: {c.get('approve', 0)} approved, {c.get('fix', 0)} fixed, "
              f"{c.get('reject', 0)} sent back, {c.get('blank', 0)} left blank")
        for w in c.get("warnings", []):
            print(f"  warning: {w}")
    print()
    print(status_table(load_dataset(args.dataset)))


def cmd_review_status(args):
    from .review import status_table
    print(status_table(load_dataset(args.dataset)))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="bhashaprobe", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)

    def common(p, needs_run=True):
        p.add_argument("--dataset", type=Path, default=QUESTIONS_PATH)
        p.add_argument("--workers", type=int, default=4)
        if needs_run:
            p.add_argument("--run", default=None, help="results/<run> (default: 'mock-demo' with --mock, else 'latest')")

    def probe_opts(p):
        p.add_argument("--mock", action="store_true", help="synthetic models, no API calls")
        p.add_argument("--models", nargs="*", help="model names from models.json (default: enabled ones)")
        p.add_argument("--langs", nargs="*")
        p.add_argument("--guard", action="store_true", help="also run every model behind ParityGuard")
        p.add_argument("--guard-model", help="model for ParityGuard's checks (default: models.json defaults.guard)")
        p.add_argument("--approved-only", action="store_true", help="only approved key facts and translations")

    def judge_opts(p):
        p.add_argument("--judge", choices=["llm", "lexical"], help="default: llm, or lexical for mock runs")
        p.add_argument("--judge-model", help="a name from the 'judges' list in models.json, or a Claude model ID "
                       "(default: models.json defaults.judge)")

    p = sub.add_parser("run", help="probe + judge + report")
    common(p); probe_opts(p); judge_opts(p); p.set_defaults(func=cmd_run)
    p = sub.add_parser("probe"); common(p); probe_opts(p); p.set_defaults(func=cmd_probe)
    p = sub.add_parser("judge"); common(p); judge_opts(p); p.set_defaults(func=cmd_judge)
    p = sub.add_parser("report"); common(p)
    p.add_argument("--judge-name"); p.set_defaults(func=cmd_report)

    p = sub.add_parser("generate", help="draft new questions from evidence files")
    p.add_argument("--evidence", nargs="*", help="evidence ids (default: all)")
    p.add_argument("--langs", nargs="*", help="default: the languages in data/questions.json")
    p.add_argument("--n", type=int, default=4, help="questions per evidence file")
    p.add_argument("--styles", nargs="*")
    p.add_argument("--model")
    p.add_argument("--out", default=str(ROOT / "data" / "generated" / "questions.generated.json"))
    p.set_defaults(func=cmd_generate)

    p = sub.add_parser("export-review", help="blind CSV for human reviewers")
    common(p)
    p.add_argument("--per-lang", type=int, default=10)
    p.add_argument("--judge-name")
    p.add_argument("--out", default=str(ROOT / "data" / "gold" / "review_sheet.csv"))
    p.set_defaults(func=cmd_export_review)

    p = sub.add_parser("calibrate", help="judge vs human agreement")
    common(p)
    p.add_argument("--labels", required=True)
    p.add_argument("--judge-name")
    p.set_defaults(func=cmd_calibrate)

    p = sub.add_parser("review-sheets", help="CSV sheets for translation and key-fact reviewers")
    p.add_argument("--dataset", type=Path, default=QUESTIONS_PATH)
    p.add_argument("--langs", nargs="*", help="default: every language in the dataset")
    p.add_argument("--out-dir", default=str(ROOT / "data" / "review"))
    p.set_defaults(func=cmd_review_sheets)

    p = sub.add_parser("apply-review", help="apply filled-in review sheets to the dataset")
    p.add_argument("sheets", nargs="+")
    p.add_argument("--dataset", type=Path, default=QUESTIONS_PATH)
    p.set_defaults(func=cmd_apply_review)

    p = sub.add_parser("review-status", help="how many translations and key facts are approved")
    p.add_argument("--dataset", type=Path, default=QUESTIONS_PATH)
    p.set_defaults(func=cmd_review_status)

    args = ap.parse_args(argv)
    if hasattr(args, "run") and args.run is None:
        args.run = "mock-demo" if getattr(args, "mock", False) else "latest"
    args.func(args)


if __name__ == "__main__":
    main()
