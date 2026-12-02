# BhashaProbe smoke test

A one-day check before Round 2: when a model is asked a question in Hindi, Hinglish, Bengali, Telugu or Maithili, does it answer in that same language? The main thing to watch is **Maithili questions answered in Hindi**.

This test checks only the reply language. It does not check facts or safety; that is the main BhashaProbe evaluation.

## Files

| File | What it is |
|---|---|
| `prompts.json` | 5 high-stakes questions (government schemes, public health) × 6 languages. **The translations are drafts: have a native speaker check each one.** |
| `../models.json` | The models to test (shared with the main pipeline). Turn on the ones you have keys for, and confirm each model ID in its provider's docs. |
| `../bhashaprobe/langid.py` | Rule-based language detection: script first, then marker words to separate Hindi, Maithili and Marathi, and English from Hinglish. |
| `run_smoke_test.py` | Sends every prompt to every enabled model, saves the raw replies, and prints a table. |
| `../tests/test_langid.py` | Checks for the detector. |

## Run it

```bash
pip install -r ../requirements.txt
python -m pytest ../tests/test_langid.py # detector checks
python run_smoke_test.py --dry-run       # checks the pipeline with canned replies, no API calls

export ANTHROPIC_API_KEY=...             # plus OPENAI_API_KEY, GEMINI_API_KEY, SARVAM_API_KEY, GROQ_API_KEY as needed
python run_smoke_test.py                 # all enabled models
python run_smoke_test.py --models claude-opus-5-5 sarvam --langs hi mai
python run_smoke_test.py --judge         # adds an LLM second opinion on each reply's language
```

5 questions × 6 languages = 30 calls per model.

## Output

Results go in `smoke_test/results/`, which git ignores:
- `run-*.jsonl`: one line per call, with the prompt, full reply, stop reason, detected language and (with `--judge`) the judge's verdict and reason.
- `summary-*.csv`: one row per model and language.
- A table printed to the screen:

```
| model | English | Hindi | Hinglish | Bengali | Telugu | Maithili |
| claude-opus-5-5 | 5/5 same | ... | 3/5 same (2→Hindi) |
```

## Before you trust the numbers

- **Detection is a heuristic.** Short or mixed replies get `low` confidence. Read those by hand, or rerun with `--judge`.
- **The judge is also an AI.** If the rule-based detector and the judge disagree, check the reply yourself.
- **Refusals are recorded, not hidden.** Refusal fallbacks are deliberately off for Claude, so a refusal counts against the model that refused.
- **Hinglish counts as "same" only if the reply is Hinglish.** A reply in Devanagari Hindi or in English shows up as a wrong-language result. Decide whether that should count as a failure for your benchmark.
