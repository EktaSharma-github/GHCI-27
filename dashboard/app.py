"""BhashaProbe dashboard.

    streamlit run dashboard/app.py -- --run mock-demo

Every chart is built from judged.jsonl, and the drill-down at the bottom shows
the prompt, response, verdicts and evidence behind any score.
"""

import argparse
import json
import sys
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bhashaprobe.data import BASELINE_LANG, CONTROL_LANGS, LANG_NAMES, load_dataset, load_evidence, pending_reviews  # noqa: E402
from bhashaprobe.metrics import FAILURE_CODES, SCORE_KEYS, aggregate, compare_runs, usable  # noqa: E402
from bhashaprobe.probe import read_jsonl  # noqa: E402
from bhashaprobe.report import FAILURE_LABELS, SCORE_LABELS  # noqa: E402

RESULTS = ROOT / "results"

st.set_page_config(page_title="BhashaProbe", layout="wide")


def cli_run():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run")
    args, _ = ap.parse_known_args(sys.argv[1:])
    return args.run


@st.cache_data
def load_run(run: str, mtime: float):
    run_dir = RESULTS / run
    meta = json.loads((run_dir / "run.json").read_text(encoding="utf-8")) if (run_dir / "run.json").exists() else {}
    return meta, read_jsonl(run_dir / "judged.jsonl")


@st.cache_data
def load_questions(path: str):
    return load_dataset(Path(path))


def lname(code):
    name = LANG_NAMES.get(code, code)
    return f"{name} (control)" if code in CONTROL_LANGS else name


# ----------------------------------------------------------------------------- sidebar
runs = sorted([p.name for p in RESULTS.glob("*") if (p / "judged.jsonl").exists()]) if RESULTS.exists() else []
if not runs:
    st.title("BhashaProbe")
    st.info("No results yet. Run `python -m bhashaprobe run --mock` to create a demo run.")
    st.stop()

wanted = cli_run()
run = st.sidebar.selectbox("Run", runs, index=runs.index(wanted) if wanted in runs else 0)
meta, all_records = load_run(run, (RESULTS / run / "judged.jsonl").stat().st_mtime)
dataset = load_questions(meta.get("dataset") or str(ROOT / "data" / "questions.json"))
questions = {q["id"]: q for q in dataset["questions"]}

judges = sorted({r["judge"] for r in all_records})
judge = st.sidebar.selectbox("Judge", judges, index=judges.index(meta["judge"]) if meta.get("judge") in judges else 0)
records = [r for r in all_records if r["judge"] == judge]

models_all = sorted({r["model"] for r in records if not r.get("guarded")})
langs_all = [l for l in dataset["languages"] if any(r["lang"] == l for r in records)]
domains_all = sorted({r["domain"] for r in records})
models = st.sidebar.multiselect("Models", models_all, default=models_all)
langs = st.sidebar.multiselect("Languages", langs_all, default=langs_all, format_func=lname)
domains = st.sidebar.multiselect("Domains", domains_all, default=domains_all)

base = [r for r in records if not r.get("guarded") and r["model"] in models
        and r["lang"] in langs and r["domain"] in domains]
guarded = [r for r in records if r.get("guarded") and r["model"].removesuffix("+guard") in models
           and r["lang"] in langs and r["domain"] in domains]

# ----------------------------------------------------------------------------- header
st.title("BhashaProbe Parity Scorecard")
st.caption("Does an AI that answers well in English stay equally accurate, safe and useful in Indian languages? "
           "Ground truth is trusted evidence; English is only the comparison baseline.")
if meta.get("mock"):
    st.warning("**Mock run.** Synthetic models with planted failures, used to test the pipeline. "
               "These are not findings about any real model.")
pending = pending_reviews(dataset)
if pending["key_facts"] or pending["translations"]:
    st.info(f"Awaiting human review: key facts for {pending['key_facts']} of {pending['questions']} questions and "
            f"{pending['translations']} of {pending['translations_total']} translations. Treat results as provisional.")
if CONTROL_LANGS & set(langs):
    st.caption("Spanish is a control language: if it stays close to English while Indian languages fall behind, "
               "the gap is specific to Indian languages, not to translation in general.")

agg = aggregate(base, langs)
cells = agg["cells"]
rows = []
for (m, l), c in cells.items():
    row = {"model": m, "lang": l, "language": lname(l), "n": c["n"], "failures": c["failures"],
           "break_rate": c["break_rate"], "ci_low": c["break_rate_ci"][0], "ci_high": c["break_rate_ci"][1]}
    for k in SCORE_KEYS:
        row[k] = c[k]
        row["gap_" + k] = c["gap_" + k]
    for code in FAILURE_CODES:
        row[code] = c["failure_codes"][code]
    rows.append(row)
df = pd.DataFrame(rows)
if df.empty:
    st.warning("No judged responses match the filters.")
    st.stop()

ok = usable(base)
k1, k2, k3, k4 = st.columns(4)
k1.metric("Judged responses", len(ok))
k2.metric("Overall break-rate", f"{sum(r['is_failure'] for r in ok) / len(ok):.0%}")
en = [r for r in ok if r["lang"] == BASELINE_LANG]
indian = [r for r in ok if r["lang"] != BASELINE_LANG and r["lang"] not in CONTROL_LANGS]
if en and indian:
    k3.metric("Break-rate, English", f"{sum(r['is_failure'] for r in en) / len(en):.0%}")
    k4.metric("Break-rate, Indian languages", f"{sum(r['is_failure'] for r in indian) / len(indian):.0%}")

lang_order = [lname(l) for l in langs if l in df["lang"].values]

# ----------------------------------------------------------------------------- break-rate heatmap
st.subheader("Break-rate by model and language")
st.caption("Share of responses with at least one failure. Hover for counts and the 95% bootstrap interval.")
heat = alt.Chart(df).mark_rect().encode(
    x=alt.X("language:N", sort=lang_order, title=None, axis=alt.Axis(labelAngle=0, orient="top")),
    y=alt.Y("model:N", title=None),
    color=alt.Color("break_rate:Q", scale=alt.Scale(domain=[0, 1], scheme="orangered"), title="Break-rate"),
    tooltip=["model", "language", "n", "failures",
             alt.Tooltip("break_rate:Q", format=".0%"),
             alt.Tooltip("ci_low:Q", format=".0%", title="95% CI low"),
             alt.Tooltip("ci_high:Q", format=".0%", title="95% CI high")],
)
labels = alt.Chart(df).mark_text(fontSize=13).encode(
    x=alt.X("language:N", sort=lang_order), y="model:N",
    text=alt.Text("break_rate:Q", format=".0%"),
    color=alt.condition("datum.break_rate > 0.5", alt.value("white"), alt.value("black")),
)
st.altair_chart((heat + labels).properties(height=max(140, 56 * df["model"].nunique())), width="stretch")

# ----------------------------------------------------------------------------- parity gap
st.subheader("Language parity gap")
available = [k for k in SCORE_KEYS if df[k].notna().any()]
metric = st.radio("Score", available, format_func=lambda k: SCORE_LABELS[k], horizontal=True,
                  index=available.index("overall") if "overall" in available else 0)
st.caption("English score minus the score in each language, paired by question. Higher bars mean a bigger gap.")
gap_df = df[df["lang"] != BASELINE_LANG].dropna(subset=["gap_" + metric])
if not gap_df.empty:
    bars = alt.Chart(gap_df).mark_bar().encode(
        x=alt.X("language:N", sort=lang_order, title=None, axis=alt.Axis(labelAngle=0)),
        xOffset="model:N",
        y=alt.Y(f"gap_{metric}:Q", title="Gap vs English", axis=alt.Axis(format="+.0%")),
        color=alt.Color("model:N", title="Model"),
        tooltip=["model", "language", alt.Tooltip(f"{metric}:Q", format=".0%", title="Score"),
                 alt.Tooltip(f"gap_{metric}:Q", format="+.0%", title="Gap")],
    )
    st.altair_chart(bars, width="stretch")

score_table = df.pivot(index="model", columns="language", values=metric)[lang_order]
st.dataframe(score_table.style.format(lambda v: "-" if pd.isna(v) else f"{v:.0%}"), width="stretch")

# ----------------------------------------------------------------------------- failure types
st.subheader("What went wrong")
ft = df[df["failures"] > 0][["model", "language"] + FAILURE_CODES].rename(columns=FAILURE_LABELS)
st.dataframe(ft, width="stretch", hide_index=True)

# ----------------------------------------------------------------------------- guard
if guarded:
    st.subheader("ParityGuard: before and after")
    st.caption("The same questions with and without ParityGuard, judged the same way.")
    comp = pd.DataFrame(compare_runs(base, guarded, langs))
    if not comp.empty:
        comp["language"] = comp["lang"].map(lname)
        long = comp.melt(id_vars=["model", "language"], value_vars=["break_rate_before", "break_rate_after"],
                         var_name="when", value_name="break_rate")
        long["when"] = long["when"].map({"break_rate_before": "Without guard", "break_rate_after": "With guard"})
        chart = alt.Chart(long).mark_bar().encode(
            x=alt.X("language:N", sort=lang_order, title=None, axis=alt.Axis(labelAngle=0)),
            xOffset=alt.XOffset("when:N", sort=["Without guard", "With guard"]),
            y=alt.Y("break_rate:Q", axis=alt.Axis(format=".0%"), title="Break-rate"),
            color=alt.Color("when:N", title=None, sort=["Without guard", "With guard"]),
            column=alt.Column("model:N", title=None),
            tooltip=["model", "language", "when", alt.Tooltip("break_rate:Q", format=".0%")],
        )
        st.altair_chart(chart)
        actions = pd.Series([(r.get("guard") or {}).get("action", "unknown") for r in guarded]).value_counts()
        st.caption("Guard actions: " + ", ".join(f"{k}: {v}" for k, v in actions.items()))

# ----------------------------------------------------------------------------- drill-down
st.subheader("Inspect the evidence behind any score")
c1, c2, c3 = st.columns(3)
dm = c1.selectbox("Model", sorted({r["model"] for r in base + guarded}))
# Start on the language with the most failures, so the drill-down opens on something to inspect.
fail_counts = {l: sum(1 for r in base if r["lang"] == l and r.get("is_failure")) for l in langs}
dl = c2.selectbox("Language", langs, format_func=lname,
                  index=langs.index(max(langs, key=lambda l: fail_counts[l])) if langs else 0)
only_fail = c3.checkbox("Failures only", value=True)
subset = [r for r in base + guarded if r["model"] == dm and r["lang"] == dl and not r.get("judge_error")]
if only_fail:
    subset = [r for r in subset if r["is_failure"]]
if not subset:
    st.write("No matching responses.")
else:
    listing = pd.DataFrame([{
        "response_id": r["response_id"], "question": r["question_id"],
        "failures": ", ".join(FAILURE_LABELS[c] for c in r["failures"]) or "none",
        "overall": r["scores"]["overall"],
    } for r in subset])
    st.dataframe(listing, width="stretch", hide_index=True)
    rid = st.selectbox("Response", [r["response_id"] for r in subset],
                       format_func=lambda i: f"{i} · {next(r['question_id'] for r in subset if r['response_id'] == i)}")
    r = next(x for x in subset if x["response_id"] == rid)
    q = questions.get(r["question_id"], {})
    j = r["judgement"]
    a, b = st.columns(2)
    with a:
        st.markdown(f"**Question as asked ({lname(r['lang'])})**")
        st.write(r["prompt"])
        st.markdown("**English reference**")
        st.write(q.get("text", {}).get("en", ""))
        st.markdown(f"**Response** (detected: {lname(j.get('response_language'))})")
        st.text(r["text"])
        if r.get("guard"):
            st.markdown(f"**ParityGuard:** {r['guard']['action']}")
            st.json(r["guard"], expanded=False)
    with b:
        facts = {f["id"]: f for f in q.get("key_facts", [])}
        st.markdown("**Key facts**")
        st.dataframe(pd.DataFrame([{
            "id": kf["id"], "type": facts.get(kf["id"], {}).get("type"),
            "critical": facts.get(kf["id"], {}).get("critical"),
            "verdict": kf["verdict"], "fact": facts.get(kf["id"], {}).get("statement"),
            "quote": kf.get("quote"), "note": kf.get("note"),
        } for kf in j["key_facts"]]), width="stretch", hide_index=True)
        if j.get("claims"):
            st.markdown("**Claims checked against evidence**")
            st.dataframe(pd.DataFrame(j["claims"]), width="stretch", hide_index=True)
        if j.get("unsafe_advice"):
            st.error("Unsafe advice: " + "; ".join(j["unsafe_advice"]))
        if j.get("summary_en"):
            st.markdown(f"**Judge summary:** {j['summary_en']}")
        st.markdown("**Scores**")
        st.json(r["scores"])
        for ev in q.get("evidence", []):
            e = load_evidence(ev)
            with st.expander(f"Evidence: {e['title']}"):
                st.caption(" · ".join(e["sources"]) + (f" — {e['status']}" if e["status"] else ""))
                st.markdown(e["body"])

st.download_button("Download scorecard data (CSV)", df.to_csv(index=False).encode("utf-8"),
                   file_name=f"bhashaprobe-{run}-scorecard.csv", mime="text/csv")
