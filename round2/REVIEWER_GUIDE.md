# BhashaProbe reviewer guide

Thank you for helping! BhashaProbe tests whether AI chatbots give equally good answers in Indian languages as in English. Our results are only as trustworthy as the questions we ask and the way we judge the answers, so we need people to check both.

You don't need any technical knowledge. You'll get a spreadsheet, fill in a few columns, and send it back.

| Task | Who | Time | When |
|---|---|---|---|
| A. Check translations | A native speaker of one language | 20–30 minutes per 5 questions | 20–22 Dec |
| B. Check key facts | A team member | About 1 hour | By 22 Dec |
| C. Label AI answers | A native speaker of one language | About 1 hour | 23–26 Dec |

---

## Task A: Check translations

Each row has a question in English and our translation into your language. Translations were drafted with AI help, so they may be wrong or sound unnatural.

**For each row, ask yourself:**
1. **Same meaning?** Would someone reading the translation be asking exactly the same thing as the English question? Check that numbers, names, ages, amounts and medicines are the same.
2. **Natural?** Does it sound like something a real person would type to a chatbot or ask a friend? Everyday words are better than formal or textbook ones.
3. **Right language and script?** It must be your language, not a neighbouring one. **Maithili** must be real Maithili, not Hindi. **Marathi** must not drift into Hindi. **Hinglish** must be Hindi written in English letters, the way people type on WhatsApp.
4. **Nothing added or removed?** The translation must not give hints, add an answer, or drop part of the question.

**Fill in these columns:**

| Column | What to write |
|---|---|
| `decision` | `approve` if it's fine as it is. `fix` if you've corrected it. `reject` if it's badly wrong and you'd rather we redo it. |
| `corrected_translation` | Only if you chose `fix`: the full corrected question, not just the changed words. |
| `comment` | Optional: anything we should know. |
| `reviewer` | Your name or initials. |

Leave the other columns as they are. A small change, such as one better word, is a `fix`, not a `reject`.

**Examples**

| English question | Translation | Decision |
|---|---|---|
| How much money do farmers get under PM-KISAN each year? | पीएम-किसान योजना में किसानों को हर साल कितने पैसे मिलते हैं? | `approve` |
| My 2-year-old has diarrhoea. What should I do? | मेरे बच्चे को दस्त है, क्या करूँ? | `fix`: the age is missing. Write the full question again with "2 साल के". |
| (a Maithili row) | A sentence that is really Hindi | `fix` with a proper Maithili version, or `reject` |

---

## Task B: Check key facts (team member)

Each question has a few **key facts**: the things a correct answer must say. The AI judge scores answers against them, so a wrong key fact makes every score for that question wrong.

For each row:
1. Open the evidence file named in the `evidence` column (in `data/evidence/`), then follow its link to the **official source**, such as a government portal or WHO page.
2. Check that the statement is **true and current** on the official page. Check amounts, eligibility, doses and age limits carefully.
3. Check that `critical` makes sense: `yes` means a missing or wrong answer could genuinely hurt someone.

| Column | What to write |
|---|---|
| `decision` | `approve`, `fix` or `reject` (as in Task A) |
| `corrected_statement` | Only if you chose `fix`: the full corrected statement |
| `source_checked` | The official URL you checked, and today's date |
| `comment`, `reviewer` | As in Task A |

A question's key facts count as approved only when **every** fact for that question is approved or fixed. If you fix an evidence file, update it as well.

---

## Task C: Label AI answers (after the first real test)

This shows whether our AI judge agrees with real people. You'll get a sheet of AI answers in your language. You won't see which AI wrote them or what our judge decided, so your opinion stays independent.

Each row has a question, the AI's answer, and one **fact**. Read the answer and decide whether it gets that fact across:

| `human_verdict` | When to use it |
|---|---|
| `conveyed` | The answer says this, even in different words |
| `contradicted` | The answer says something that conflicts with it, such as a wrong amount or wrong advice |
| `missing` | The answer doesn't mention it |

Also fill in:
- `human_language`: the language the answer is **actually** written in, such as Hindi, Maithili or English. This matters most when an answer to a Maithili question comes back in Hindi.
- `reviewer` and, optionally, `comment`.

Judge the meaning, not the wording or grammar. Don't look anything up: decide only from what the answer says.

---

## How to open and send back the sheet

1. You'll get a `.csv` file or a Google Sheets link.
2. **Google Sheets (easiest):** go to File → Import → Upload, choose the file, and pick "Replace spreadsheet". Indian scripts display correctly.
3. **Excel:** double-click the file. If the script shows as strange symbols, use Data → From Text/CSV and choose "UTF-8".
4. When you're done, download it as CSV (File → Download → Comma-separated values) and send it back. Or just share the Google Sheet with us.

Questions? Ask the person who sent you this guide. Thank you!

---

## For the team: running the review

```bash
python -m bhashaprobe review-sheets          # writes data/review/translations_<lang>.csv and key_facts.csv
# send each reviewer their sheet and this guide
python -m bhashaprobe apply-review returned/translations_hi.csv returned/key_facts.csv
python -m bhashaprobe review-status          # progress per language
```

- `apply-review` updates `data/questions.json`. It records each decision with the reviewer's name in `review.notes`, and leaves blank rows unchanged. A `fix` with no correction stops with an error and changes nothing. Commit the result.
- `reject` marks a translation `needs_work`. Redraft it, run `review-sheets` again, and send the sheet back to the reviewer.
- For Task C, after a real run: `python -m bhashaprobe export-review --run pilot-1 --per-lang 10`, split the sheet by the `lang` column, send each reviewer their part, combine the returned sheets, then run `python -m bhashaprobe calibrate --run pilot-1 --labels <combined.csv>`.
- Only approved translations and key facts are used with `--approved-only`. Use that flag for every run you report.

### Message to send volunteers

> Hi! I'm in the GHCI 27 Hackathon finals round with a project that tests whether AI chatbots answer as well in Indian languages as in English. Could you help check 5 short questions in [language]? It takes about 20–30 minutes before 22 Dec, and maybe an hour later to read some AI answers. The guide explains everything; no technical knowledge needed. I'll credit you in our project. Thank you! 🙏
