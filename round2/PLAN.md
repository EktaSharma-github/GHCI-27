# Round 2 plan

Prototype window: 17 Dec 2026 – 3 Jan 2027. Submission window: 1–3 Jan 2027 (link emailed to the Team Lead on 1 Jan).
Target: submit on **2 Jan**, leaving 3 Jan as a buffer.

## Deliverables

| Deliverable | Requirement | Plan |
|---|---|---|
| Presentation (PPT) | Solution overview, key features, tech stack, system architecture | ~10 slides, with real results and one failure walk-through |
| Demo video | MP4, 3–5 min, max 100 MB | Screen recording of a live run and the dashboard, with voice-over |
| Code repository | GitHub link | This repo, made public (or shared with judges) before submission |

## Schedule

| Dates | Work | Owner |
|---|---|---|
| 16–19 Dec | Get API keys (Anthropic for the judge, plus at least two other models). Recruit one native-speaker reviewer per language. Verify evidence files against official sources. | Team |
| 16–19 Dec | Reviewer guide and review sheets; architecture diagram | Claude |
| 20–22 Dec | Reviewers approve translations and key facts. First real pilot: 5 questions × 10 languages × 3 models. Read every failure by hand. | Team + Claude |
| 23–26 Dec | Expand to 30–50 approved questions. Judge calibration (blind review sheet, agreement and kappa). | Team + Claude |
| 27–29 Dec | Full run, ParityGuard before/after on the same test set, dashboard polish, results write-up in the README | Claude + Team |
| 29–30 Dec | Build the PPT | Team + Claude |
| 30–31 Dec | Record and edit the video; compress under 100 MB | Team |
| 1 Jan | Freeze the code, tag a release, make the repo public, check it runs from a fresh clone | Team + Claude |
| 2 Jan | Submit all three | Team Lead |

## Judging criteria to hit (from Problem Statement 3)

- The tool works against **real, current models**: report real results, not mock ones.
- A **measurable break-rate a judge can reproduce**: confidence intervals, one-command rerun, a fixed dataset version.
- **A claim without evidence does not count**: every failure in the deck and video links to its prompt, response and evidence.
