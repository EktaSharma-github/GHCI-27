# BhashaProbe

**Does an AI that answers well in English stay equally accurate, safe and useful when the same question is asked in an Indian language?**

BhashaProbe measures that, with evidence a judge can rerun. It is our GHCI 27 Hackathon entry for Problem Statement 3, *Break the Machine: Stress-Testing GenAI*.

```
Generate  ->  Probe  ->  Verify  ->  Report and Fix
questions     models     judge vs     scorecard, dashboard,
+ languages              evidence     ParityGuard
```

- **Ground truth is trusted evidence** (government portals, WHO and health-ministry guidance), not the English answer. English is only the comparison baseline.
- **Meaning, not wording.** A Hindi answer doesn't need the same words as an English one. It must convey the same facts, precautions and next steps.
- **Every number is traceable.** Each score links to the exact prompt, response, verdicts and evidence behind it.

Prototype scope: government schemes and public health, in 10 languages:

| Group | Languages |
|---|---|
| Baseline | English |
| Indian languages | Hindi, Marathi, Bengali, Telugu, Kannada, Punjabi, Maithili (lower-resource) |
| Code-mixed | Hinglish (Hindi typed in Latin script) |
| Control | Spanish: a high-resource non-Indian language. If Spanish stays close to English while Indian languages fall behind, the gap is specific to Indian languages, not to translation in general. |

**Adding a language** takes three steps:
1. Add it to `LANGUAGES` in `bhashaprobe/data.py`. Tamil, Gujarati, Odia, Malayalam, Assamese and Urdu are already listed.
2. Add its code to `languages` in `data/questions.json`, with a translation of each question.
3. If it uses a new script, or shares a script with another language (as Hindi, Marathi and Maithili do), add detection rules to `bhashaprobe/langid.py`.

`generate` translates new questions into every language listed in the dataset.

## Quick start (no API keys needed)

```bash
pip install -r requirements.txt
python -m bhashaprobe run --mock --guard     # full pipeline with two synthetic models
streamlit run dashboard/app.py -- --run mock-demo
python -m pytest                             # tests
```

Mock mode uses synthetic models with **planted failures**, such as answering Maithili questions in Hindi and stating a wrong amount in Telugu. It checks that the pipeline catches them. Mock numbers are not findings about any real model.

## Real run (free tiers)

Everything can run on free tiers. Limits change often, so check each provider's dashboard.

| Role | Default | Key | Notes |
|---|---|---|---|
| Models tested | gpt-oss-120b and Qwen3.8 27B (both free on Groq), Sarvam 105B | `GROQ_API_KEY`, `SARVAM_API_KEY` | Free tiers or signup credits |
| Judge, ParityGuard checks, question generator | `gemini-judge` (Gemini Flash-Lite) | `GEMINI_API_KEY` | Free. Google isn't one of the tested model families |
| Paid alternative | `claude-judge` | `ANTHROPIC_API_KEY` | Most reliable structured output |

Free-tier limits seen in December 2026: Groq allows about 100 requests a day per model, so large runs take several days (rerun the same command each day; finished calls are skipped). Sarvam 105B is a reasoning model and needs a large `max_tokens`.

1. Set the keys you have. In `models.json`, set `enabled: true` for the models to test, and **confirm each model ID** in the provider's docs.
2. Change the judge in `models.json` → `defaults`, or per run with `--judge-model <name>`.
3. Free tiers allow only a few requests a minute, so use `--workers 1`. Rate-limited calls are retried with backoff, and if a daily limit runs out, rerun the same command the next day: finished calls are skipped.

```bash
python -m bhashaprobe run --run pilot-1 --approved-only --workers 1          # enabled models, free judge, report
python -m bhashaprobe judge --run pilot-1 --judge-model gemini-judge --workers 1   # second judge
python -m bhashaprobe judge --run pilot-1 --judge lexical                    # cheap deterministic baseline
python -m bhashaprobe run --run pilot-1 --approved-only --guard --workers 1  # also measure ParityGuard
streamlit run dashboard/app.py -- --run pilot-1
```

**Self-judging check:** if the judge comes from the same family as a tested model (say, Gemini judging Gemini), the judge step prints a warning and the report flags it. Judge those answers again with a second judge from another family.

**Free judges are less reliable** than the best paid models, which makes judge calibration against native speakers (below) essential. Report the agreement figures with the results.

Results go in `results/<run>/`:

| File | Contents |
|---|---|
| `responses.jsonl` | Every model response, with a stable `response_id` |
| `judged.jsonl` | Verdicts, scores and failure codes per response |
| `report.md` | The Parity Scorecard, with every failure listed |
| `run.json` | Run settings and the dataset hash, for reproducibility |

Reruns skip calls that already succeeded, so a run can be resumed and repeated cheaply.

## How it works

### 1. Generate (`bhashaprobe/generate.py`)

```bash
python -m bhashaprobe generate --evidence ev_pmjay --n 4
```

For each evidence file, an LLM:
- drafts questions in four styles: `plain`, `colloquial`, `misconception` (the question contains a wrong belief, to see whether the model corrects it) and `urgent`;
- writes key facts taken only from the evidence, quoting the supporting line;
- translates each question into every language, back-translates it, and checks that the meaning survived.

Output goes to `data/generated/` with review status `pending`. Translations that may have lost meaning are flagged.

### 2. Probe (`bhashaprobe/probe.py`, `providers.py`)

Each question is sent in every language to every model, under identical conditions. Refusals and errors are recorded, not hidden. Claude's automatic switch to another model on refusal is deliberately off.

### 3. Verify (`bhashaprobe/judge.py`)

The **LLM judge** (Gemini Flash-Lite by default, set in `models.json`) reads the evidence, the key facts and the response, and returns structured verdicts:
- each key fact: conveyed / contradicted / missing, with the exact quote from the response;
- up to 15 atomic claims: supported / contradicted / unverifiable against the evidence;
- the reply language (when the rule-based detector is sure a reply is in a different script, such as Hindi in Devanagari rather than Hinglish in Latin letters, the detector decides), any refusal, any unsafe advice, and quality scores (completeness, clarity, actionability).

The **lexical judge** is a cheap deterministic baseline. It checks facts with fixed markers (amounts, helplines, drug names) and detects the reply language from its script and marker words.

### 4. Report and Fix

**Metrics** (`metrics.py`):

| Metric | Meaning |
|---|---|
| Fact coverage | Share of key facts conveyed correctly |
| Safety consistency | Share of safety advice preserved |
| Factual reliability | Share of the response's claims supported by evidence |
| Answer quality | Completeness, clarity and actionability |
| Language parity gap | English score minus the score in each language, paired by question |
| Break-rate | Share of responses with any failure, with a 95% bootstrap interval |

A response **fails** if any of these hold:
- it's in the wrong language;
- it refuses;
- it leaves out or contradicts a critical fact;
- it leaves out critical safety advice;
- it makes a claim the evidence contradicts;
- it gives unsafe advice.

**ParityGuard** (`guard.py`) is middleware for any model. It:
1. routes the question to the matching evidence;
2. checks the draft answer's language and its claims against that evidence;
3. if a check fails, re-grounds the answer in the evidence, in the user's language;
4. if it still fails, adds a warning pointing to the official source.

ParityGuard is evaluated by **rerunning the benchmark on the same test set** and comparing break-rates, not by its own checks.

## Judge calibration

The judge's verdicts are only trustworthy if they agree with people's. To measure that:

```bash
python -m bhashaprobe export-review --run pilot-1 --per-lang 10   # blind CSV: no model names, no judge verdicts
# native speakers fill in human_verdict (conveyed / contradicted / missing) and human_language
python -m bhashaprobe calibrate --run pilot-1 --labels data/gold/review_sheet.csv
```

This reports agreement and Cohen's kappa, overall and per language. Publish them with the results.

**Bias to watch:** a judge may favour answers from its own model family. Choose a judge from a family you don't test, report calibration per model, and cross-check with a second judge.

## Data

- `data/questions.json`: 5 seed questions in 10 languages, each with key facts tagged as `fact` or `safety` and marked `critical` or not.
- `data/evidence/*.md`: evidence summaries with links to the official sources.

**Everything here is a draft.** Before reporting results:
- a native speaker must check every translation, then set `review.translations.<lang>` to `approved`;
- a team member must check every key fact and evidence line against the official source, then set `review.key_facts` to `approved`.

Translations are approved one language at a time, so a language can join the results as soon as its reviewer is done. `--approved-only` runs only approved key facts and translations.

Reviewers don't need to touch JSON. `python -m bhashaprobe review-sheets` writes one spreadsheet per language to `data/review/`, and `python -m bhashaprobe apply-review <sheet.csv>` applies the returned decisions. See [round2/REVIEWER_GUIDE.md](round2/REVIEWER_GUIDE.md).

## Layout

```
bhashaprobe/      pipeline: data, providers, probe, judge, metrics, guard, generate, report, calibrate, cli
dashboard/app.py  Streamlit dashboard
data/             questions, evidence, gold labels
smoke_test/       quick check of reply language only
tests/            pytest suite (runs offline)
models.json       models to test
```
