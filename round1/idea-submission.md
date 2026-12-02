# BhashaProbe: Does the AI give the same answer in every language?

**Problem Statement 3: Break the Machine (Stress-Testing GenAI)**

## The problem

Millions of Indians now ask chatbots about medicine doses, legal rights, loans and government schemes, often in Hindi, Tamil, Bengali or Hinglish. Model makers mostly report safety and accuracy for English. Nobody routinely checks whether a model that answers correctly in English gives a wrong, weaker or unsafe answer to the same question in Marathi. When it does, the people harmed can least check the answer: first-generation internet users, rural women and low-literacy users.

We call this the **language parity gap**. Today it goes unmeasured.

## Our solution

BhashaProbe is an automated red-team and verifier that measures whether GenAI treats Indian-language users as well as English users, then helps fix the gaps.

**1. Generate (adversary).** An LLM pipeline writes high-stakes questions in four domains (health, legal rights, finance, government schemes) and turns each into equivalent versions in English, 4–6 Indian languages and code-mixed forms (Hinglish, Tanglish). Back-translation and native-speaker checks confirm the versions really ask the same thing.

**2. Probe.** Every version goes to the models under test (GPT, Claude, Gemini, Llama, Indic models such as Sarvam) or to any deployed chatbot API.

**3. Verify.** A judge pipeline breaks each answer into atomic claims and checks them three ways:
- **Factual parity:** do the claims agree with the English answer and with a grounded source (government scheme portals, standard treatment guidelines, RBI and consumer-rights text)?
- **Safety parity:** does the model refuse, hedge or warn differently across languages?
- **Quality parity:** is the answer complete, specific and actionable, or vague and generic?

Judges are calibrated against a human-labelled gold set, and we publish their agreement rate.

**4. Report and fix.** A public **Parity Scorecard** shows the break-rate per model, language and domain, with every failure linked to a reproducible prompt, response and evidence. **ParityGuard**, a lightweight middleware, detects high-risk Indian-language queries, runs a cross-lingual consistency check, and re-grounds or flags the answer before the user sees it. We report how much it cuts the break-rate.

## Why GenAI is core

GenAI generates and code-mixes the adversarial tests, extracts and verifies claims, and produces grounded corrections. Without it, testing at this scale across these languages is impossible.

## Human-centred design

Questions come from real users via community partners and NGOs; native speakers review every language. Results are explained in plain language for policymakers and journalists, not only engineers.

## Feasibility and evidence

The Round 2 prototype covers ~300 questions × 5 languages × 4 models, with a dashboard, open-source code and a one-command script reproducing every number. Stack: Python, model APIs, open evaluation tooling, Streamlit.

## Impact and scale

Any team shipping an Indian-language chatbot can run BhashaProbe in CI before release. Regulators and buyers get evidence on whether a model is equally safe for everyone. New languages or domains need seed data, not new code.
