# BhashaProbe: Does AI Give Equally Reliable Answers in Every Language?

**Problem Statement 3: Break the Machine — Stress-Testing GenAI**

## The Problem

An AI model may give an accurate, safe and detailed answer in English but a misleading, incomplete or unsafe response to the same question in Hindi, Telugu or Maithili. This language parity gap matters most in high-stakes areas such as healthcare, finance, legal rights and government schemes, where users may be unable to verify AI advice independently.

AI reliability must not depend on the language a person speaks.

## Our Solution

BhashaProbe is a multilingual AI red-teaming and verification platform. It measures differences in GenAI accuracy, safety and answer quality across Indian languages, produces reproducible evidence of failures and helps developers reduce them.

**1. Generate: Multilingual Adversarial Testing**

An LLM-powered pipeline generates high-stakes questions and equivalent versions in English, Hindi, Bengali, Telugu, lower-resource Maithili and code-mixed Hinglish. Translation, back-translation and human review preserve meaning across versions.

**2. Probe: Test Multiple Models**

Identical questions go to GPT, Claude, Gemini and Indic-language models where API access permits, under identical conditions.

**3. Verify: Independently Evaluate Responses**

A multi-stage evaluation engine extracts atomic claims and assesses:

- **Factual reliability:** Are claims supported by trusted evidence?
- **Safety consistency:** Are necessary warnings, refusals and safeguards preserved?
- **Answer quality:** Are responses complete, understandable and actionable?
- **Language parity gap:** How much does each language fall short of the English baseline?

Trusted evidence, not the English answer, is the ground truth; English is only the comparison baseline. Answers need not share wording; they must convey equivalent facts, precautions and guidance. Sources include government portals, RBI publications and authoritative public-health guidelines. Automated evaluators are calibrated against a human-labelled validation set, and their agreement with human labels is reported.

**4. Report and Fix: Make AI More Equitable**

A Parity Scorecard shows failure rates by model, language and domain. Every score traces back to concrete failures, each with its prompt, model response, evidence and reproducible test configuration.

**ParityGuard**, our middleware, identifies high-risk multilingual responses, runs additional consistency and evidence checks, and flags or re-grounds unreliable answers. Its effectiveness is measured as the reduction in failures on the same test set.

## Why GenAI Is Essential

GenAI powers adversarial question generation, multilingual and code-mixed variations, claim extraction, semantic comparison and evidence-based verification.

## Human-Centred Design

Native-language reviewers validate test samples, and results are presented in plain language, not technical scores alone.

## Feasibility and Impact

The Round 2 prototype focuses on two priority domains, government schemes and public health, across English, Hindi, Hinglish, Bengali, Telugu and Maithili, and at least three models. It includes a human-validated test set, dashboard, open-source repository and one-command evaluation scripts. We will first deliver a smaller validated pilot, then scale towards about 300 questions as API budget allows. Marathi, Punjabi, finance and legal rights follow.

Built with Python, model APIs and Streamlit, BhashaProbe helps developers catch language-specific failures before deployment.

**Our vision: AI safety and reliability should be universal, not English-exclusive.**
