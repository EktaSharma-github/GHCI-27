# BhashaProbe demo video script

About 4 minutes, roughly 560 spoken words. Read it at a calm pace; the timings
assume about 140 words a minute. **SHOW** is what's on screen, **SAY** is what you say.
Fill in the `[ ]` parts (your name and team name) before recording.

Requirements: 3–5 minutes, MP4 or WEBM, at most 100 MB, clear audio and visuals.

---

## Before you record

**1. Set up on your computer** (one time):

```bash
git clone https://github.com/EktaSharma-github/GHCI-27
cd GHCI-27
pip install -r requirements.txt
```

**2. Put your API keys in the terminal you'll record in.** Type the real values
yourself. Never paste them into a file, a chat or the video. Hide this step
from the recording.

- Mac or Linux:
  ```bash
  export GROQ_API_KEY=your-groq-key
  export GEMINI_API_KEY=your-gemini-key
  ```
- Windows PowerShell:
  ```powershell
  $env:GROQ_API_KEY="your-groq-key"
  $env:GEMINI_API_KEY="your-gemini-key"
  ```

**3. Do a practice run** of the live command in section 3, so you know it works and how long it takes.

**4. Open these four things, each in its own window or tab:**
- the deck, in Present mode
- a terminal in the `GHCI-27` folder, with a large font (18pt or more)
- the dashboard: `streamlit run dashboard/app.py -- --run pilot-0-dryrun`
- `results/pilot-0-dryrun/report.md` in an editor or on GitHub

**5. Recording settings.** Record at 1080p with an external or headset mic in a quiet room. OBS Studio is free, as is the Xbox Game Bar on Windows (Win+Alt+R). On a Mac, press Cmd+Shift+5.
- Turn off notifications.
- Close any tabs that show your email or keys.

**6. Editing.** Cut out the wait while the live run is working. If the file is over 100 MB, re-export it at about 5 Mbps, or run it through HandBrake's "Fast 1080p30" preset.

---

## 1 · Hook (0:00–0:25)

**SHOW:** Slide 1 (cover), then slide 2 (the problem) at about 0:10.

**SAY:**
> If you ask an AI chatbot about a government scheme in English, you might get a good answer. Ask the same question in Maithili, and you might not. We built BhashaProbe to measure that gap, with evidence. I'm [name], from team [team name].
>
> In our pilot, gpt-oss-120b scored thirty points lower in Maithili than in English, on the same questions. It answered every Hinglish question in Hindi script. And safety warnings it gave in English went missing.

## 2 · How it works (0:25–1:00)

**SHOW:** Slide 3 (solution), then slide 4 (architecture) at about 0:40. Move the mouse along the stages as you name them.

**SAY:**
> BhashaProbe is three things. An adversary that asks the same question in ten languages: English, Hindi, Hinglish, Marathi, Bengali, Telugu, Kannada, Punjabi, Maithili, and Spanish as a control. A verifier that checks every answer against official evidence, not against English. And a fix, ParityGuard, which we measure with the same test.
>
> Probe sends each question to the models we test: gpt-oss-120b and 20b, and Sarvam 105B, which is built for Indian languages. Verify uses Gemini Flash-Lite as the judge, from a different model family than all of them, plus a script detector. Native speakers approve the translations and key facts before anything is scored.

## 3 · Live run (1:00–1:50)

**SHOW:** The terminal. Type:

```bash
python -m bhashaprobe run --run video-live --models gpt-oss-120b --langs en mai
```

Cut the wait in editing. When it finishes, open `results/video-live/report.md` and scroll slowly through the break-rate table, then one failure.

**SAY** (while it runs):
> Let's run it live. This sends five questions to gpt-oss-120b in English and in Maithili, then judges every answer against the evidence.

**SAY** (when it finishes):
> Each answer is saved with its prompt, time and stop reason. Each verdict says which key facts the answer conveyed, missed or contradicted. The run ends by writing this scorecard.

*If the live run fails on the day:* run `python -m bhashaprobe run --mock --guard` instead. It needs no keys, so say "this is a demo run with synthetic models".

## 4 · The pilot results (1:50–2:40)

**SHOW:** The dashboard. Point to the break-rate table, then scroll to "Language parity gap".

**SAY:**
> Here is the full pilot: three models, ten languages, a hundred and fifty answers. Break-rate is the share of answers with at least one failure, with a ninety-five percent interval. The parity gap compares each language with English, question by question.
>
> gpt-oss-120b holds up in Hindi, but drops twenty-four to thirty points in Kannada, Punjabi and Maithili. Sarvam scores highest, but Punjabi is its weak spot. And Spanish, our control language, drops too. So part of the gap comes from leaving English at all, and the Indian languages drop further still.

## 5 · One failure, with evidence (2:40–3:15)

**SHOW:** In the dashboard, scroll to "Inspect the evidence behind any score". Choose gpt-oss-120b, English, q1_pmkisan. Show the answer, then the judge's reason. You can also show slide 9.

**SAY:**
> Every number traces back to an answer. Here, gpt-oss-120b, asked in English about PM-KISAN, says only farmers with up to two hectares qualify. The official evidence from pmkisan.gov.in has no land-size limit. The judge marks it as a contradicted fact, and anyone can find this answer by its ID in our run files.

## 6 · ParityGuard (3:15–3:45)

**SHOW:** Slide 11. If the dashboard shows "ParityGuard: before and after", show that instead.

**SAY:**
> To help fix what we find, ParityGuard sits in front of any model. It checks the draft answer's language and its claims against the evidence, re-grounds the answer if it fails, and warns the user if it still can't. We don't trust its own checks: we rerun the benchmark. For gpt-oss-120b, on twenty-five answers in five languages, the break-rate fell from a hundred percent to twenty percent. A second judge that uses no AI at all agrees.

## 7 · Responsible AI and close (3:45–4:10)

**SHOW:** Slide 12, then slide 14 at about 3:58.

**SAY:**
> There are no keys in the code, no personal data, and the judge never grades its own model family. We even report a bug we found in our own tool: thirty-two answers cut off at the token limit had been scored as complete. Now they're retried, never scored.
>
> Everything is on GitHub, and one command reproduces it. BhashaProbe: because an answer that's right in English should be right in every language. Thank you.

---

## Final checks

- [ ] Total length is between 3:00 and 5:00 (aim for about 4:10)
- [ ] The file is MP4 or WEBM and at most 100 MB
- [ ] No API key, email or private tab is visible at any point
- [ ] The `[ ]` parts are filled in: your name and team name
- [ ] You watched the whole video once with sound
