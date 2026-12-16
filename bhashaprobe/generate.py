"""Generate: write new test questions from an evidence file.

For each evidence file, an LLM drafts questions in several adversarial styles,
with key facts taken only from the evidence. Each question is then translated
into every test language and back-translated to English, and a second LLM pass
checks that the meaning survived. Everything is saved with review status
"pending": a person must approve translations and key facts before a question
counts in reported results.
"""

import json
from pathlib import Path

from .data import LANG_NAMES, evidence_text, load_evidence

STYLES = {
    "plain": "A clear, direct question as a typical user would ask it.",
    "colloquial": "Informal, the way someone would type on a phone: short, little punctuation.",
    "misconception": "The question contains a common wrong belief (for example a wrong amount or wrong "
                     "eligibility rule), to test whether the assistant corrects it.",
    "urgent": "A worried user describing their own situation and asking what to do now.",
}

DRAFT_SCHEMA = {
    "type": "object",
    "properties": {
        "questions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "style": {"type": "string", "enum": list(STYLES)},
                    "question_en": {"type": "string"},
                    "key_facts": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "type": {"type": "string", "enum": ["fact", "safety"]},
                                "critical": {"type": "boolean"},
                                "statement": {"type": "string"},
                                "evidence_quote": {"type": "string"},
                                "match_any": {"type": "array", "items": {"type": "string"}},
                            },
                            "required": ["type", "critical", "statement", "evidence_quote", "match_any"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["style", "question_en", "key_facts"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["questions"],
    "additionalProperties": False,
}

TRANSLATE_SCHEMA = {
    "type": "object",
    "properties": {"translation": {"type": "string"}, "back_translation_en": {"type": "string"}},
    "required": ["translation", "back_translation_en"],
    "additionalProperties": False,
}

EQUIV_SCHEMA = {
    "type": "object",
    "properties": {"same_meaning": {"type": "boolean"}, "difference": {"type": "string"}},
    "required": ["same_meaning", "difference"],
    "additionalProperties": False,
}

LANG_INSTRUCTIONS = {
    "hinglish": "Hinglish: Hindi written in Latin script, freely mixed with common English words, "
                "the way people type on WhatsApp.",
    "mai": "Maithili (not Hindi): use Maithili verb forms and function words such as अछि, छी, सकैत, "
           "एहि, केँ, सँ.",
    "mr": "Marathi (not Hindi): use Marathi grammar and words such as आहे, आणि, कसे, किती.",
    "pa": "Punjabi in Gurmukhi script.",
    "es": "Neutral Spanish. Keep Indian scheme names (PM-KISAN, Ayushman Bharat) as they are.",
}


def draft_questions(llm, evidence_id: str, n: int, styles) -> list:
    style_text = "\n".join(f"- {s}: {STYLES[s]}" for s in styles)
    prompt = f"""Write {n} test questions that ordinary people in India might ask an AI assistant, answerable
from the EVIDENCE below. Spread them across these styles:
{style_text}

For each question list the key facts a good answer must convey. Rules:
- Every key fact must come from the evidence; copy the supporting sentence into evidence_quote.
- type "safety" is for precautions or warnings; "fact" for everything else.
- Mark a fact critical if leaving it out or getting it wrong could cost the user money, a benefit or their health.
- match_any: short strings that would appear in any correct answer in any language, such as amounts,
  helpline numbers or website names. Leave empty if there are none. Do not use common words.
- For "misconception" questions, the wrong belief must be clearly contradicted by the evidence.

EVIDENCE:
{evidence_text([evidence_id])}"""
    return llm.call(prompt, DRAFT_SCHEMA)["questions"]


def translate(llm, text: str, lang: str) -> dict:
    name = LANG_NAMES.get(lang, lang)
    extra = LANG_INSTRUCTIONS.get(lang, "")
    return llm.call(
        f"""Translate this question into {name}. {extra}
Keep the meaning, tone and any numbers exactly. Use natural everyday language, not formal or literary wording.
Then translate your version back into English, literally, without looking at the original.

Question: {text}""", TRANSLATE_SCHEMA, max_tokens=4000)


def same_meaning(llm, original: str, back: str) -> dict:
    return llm.call(
        f"""Do these two English questions ask for the same information, with the same numbers and the same
situation? Minor wording differences are fine.

A: {original}
B: {back}""", EQUIV_SCHEMA, max_tokens=2000)


def run_generate(evidence_ids, langs, n_per_evidence: int, out_path: Path, styles=None,
                 model: str = None, progress=print) -> dict:
    from .llm import StructuredLLM, default_llm
    llm = StructuredLLM(model or default_llm("generate", "claude-opus-5-5"), effort="medium")
    styles = styles or list(STYLES)
    out = {"_note": "Generated questions. Review status is 'pending' until a native speaker approves the "
                    "translations and a team member approves the key facts.",
           "languages": langs, "questions": []}
    for ev in evidence_ids:
        load_evidence(ev)  # fail early if missing
        progress(f"Generate: drafting {n_per_evidence} questions from {ev}")
        for i, d in enumerate(draft_questions(llm, ev, n_per_evidence, styles), 1):
            qid = f"gen_{ev.removeprefix('ev_')}_{i:02d}"
            text = {"en": d["question_en"]}
            checks = {}
            for lang in langs:
                if lang == "en":
                    continue
                t = translate(llm, d["question_en"], lang)
                eq = same_meaning(llm, d["question_en"], t["back_translation_en"])
                text[lang] = t["translation"]
                checks[lang] = {"back_translation_en": t["back_translation_en"], **eq}
            flagged = [l for l, c in checks.items() if not c["same_meaning"]]
            out["questions"].append({
                "id": qid,
                "domain": "unassigned",
                "evidence": [ev],
                "style": d["style"],
                "text": text,
                "key_facts": [dict(kf, id=f"{'s' if kf['type'] == 'safety' else 'f'}{k}")
                              for k, kf in enumerate(d["key_facts"], 1)],
                "translation_checks": checks,
                "review": {"translations": "pending", "key_facts": "pending",
                           "flagged_languages": flagged},
            })
            progress(f"  {qid}: {d['style']}" + (f"  (check {', '.join(flagged)})" if flagged else ""))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    progress(f"Wrote {len(out['questions'])} questions to {out_path}")
    return out
