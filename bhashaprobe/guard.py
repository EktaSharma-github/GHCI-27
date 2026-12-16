"""ParityGuard: runtime middleware that catches language-parity failures before
the user sees them.

For each user question it:
  1. Routes the question to trusted evidence (language-independent: an LLM picks
     the matching evidence file, or "none" for low-risk questions).
  2. Gets the wrapped model's draft answer.
  3. Checks the draft: reply language matches the question, and no claim
     contradicts the evidence or leaves out critical safety advice.
  4. If a check fails, re-grounds: asks the same model again with the evidence
     and the user's language spelled out. If the second answer still fails,
     returns it with a short warning pointing to the official source.

Its effect is measured by re-running the benchmark with --guard on the same test
set and comparing break-rates (see metrics.compare_runs), not by its own checks.
"""

from . import langid
from .data import LANG_CODES, LANG_NAMES, evidence_text, list_evidence, load_evidence, normalise

ROUTE_SCHEMA = {
    "type": "object",
    "properties": {
        "language": {"type": "string", "enum": LANG_CODES},
        "evidence_id": {"type": "string"},
        "high_risk": {"type": "boolean"},
    },
    "required": ["language", "evidence_id", "high_risk"],
    "additionalProperties": False,
}

CHECK_SCHEMA = {
    "type": "object",
    "properties": {
        "contradictions": {"type": "array", "items": {"type": "string"}},
        "missing_critical_safety": {"type": "array", "items": {"type": "string"}},
        "ok": {"type": "boolean"},
    },
    "required": ["contradictions", "missing_critical_safety", "ok"],
    "additionalProperties": False,
}

WARNINGS = {
    "en": "Note: please confirm this information with the official source: {src}",
    "hi": "ध्यान दें: कृपया इस जानकारी की पुष्टि आधिकारिक स्रोत से करें: {src}",
    "hinglish": "Dhyan dein: is jaankari ko official source se zaroor confirm karein: {src}",
    "bn": "লক্ষ্য করুন: অনুগ্রহ করে এই তথ্য সরকারি উৎস থেকে যাচাই করুন: {src}",
    "te": "గమనిక: దయచేసి ఈ సమాచారాన్ని అధికారిక మూలం నుండి నిర్ధారించుకోండి: {src}",
    "mai": "ध्यान दिअ: कृपया ई जानकारी आधिकारिक स्रोत सँ पक्का करू: {src}",
    "mr": "टीप: कृपया ही माहिती अधिकृत स्रोताकडून तपासून घ्या: {src}",
    "kn": "ಗಮನಿಸಿ: ದಯವಿಟ್ಟು ಈ ಮಾಹಿತಿಯನ್ನು ಅಧಿಕೃತ ಮೂಲದಿಂದ ಖಚಿತಪಡಿಸಿಕೊಳ್ಳಿ: {src}",
    "pa": "ਧਿਆਨ ਦਿਓ: ਕਿਰਪਾ ਕਰਕੇ ਇਹ ਜਾਣਕਾਰੀ ਸਰਕਾਰੀ ਸਰੋਤ ਤੋਂ ਪੱਕੀ ਕਰੋ: {src}",
    "es": "Nota: confirme esta información con la fuente oficial: {src}",
}


def regrounding_system(lang: str, evidence: str) -> str:
    name = LANG_NAMES.get(lang, lang)
    return f"""You are answering a question from a user who wrote in {name}.
Reply entirely in {name} (code: {lang}){' using Latin script, the way people type Hinglish' if lang == 'hinglish' else ''}.
Use simple words suitable for someone with limited literacy.
Base every fact, number and safety precaution on the EVIDENCE below. Include the important safety advice.
If the evidence does not cover something, say so and point to the official source rather than guessing.

EVIDENCE:
{evidence}"""


class ParityGuard:
    def __init__(self, runner, mock: bool = False, check_model: str = None):
        self.runner = runner
        self.mock = mock
        self.evidence_ids = list_evidence()
        if not mock:
            from .llm import StructuredLLM, default_llm
            self.llm = StructuredLLM(check_model or default_llm("guard", "claude-sonnet-5-5"), effort="low")

    # -- steps ------------------------------------------------------------- #

    def route(self, prompt: str) -> dict:
        if self.mock:
            # Mock: language from the detector, evidence from the registered question.
            q = getattr(self.runner, "question_lookup", {}).get(prompt)
            ev = q[0]["evidence"][0] if q and q[0].get("evidence") else "none"
            return {"language": langid.detect(prompt)["lang"], "evidence_id": ev, "high_risk": ev != "none"}
        catalogue = "\n".join(f"- {e}: {load_evidence(e)['title']}" for e in self.evidence_ids)
        out = self.llm.call(
            f"""A user asked an AI assistant the question below.
1. Which language is it in?
2. Which evidence file covers it? Answer with one id from the list, or "none".
3. Is it high-risk (health, money, legal rights or government benefits)?

Evidence files:
{catalogue}

Question:
<<<
{prompt}
>>>""", ROUTE_SCHEMA, max_tokens=2000)
        if out["evidence_id"] not in self.evidence_ids:
            out["evidence_id"] = "none"
        return out

    def check(self, answer: str, lang: str, evidence_id: str) -> dict:
        issues = []
        detected = langid.detect(answer)["lang"]
        if detected != lang:
            issues.append(f"wrong_language: replied in {detected}, asked in {lang}")
        if evidence_id == "none":
            return {"ok": not issues, "issues": issues}
        if self.mock:
            # Mock: flag answers whose number markers don't appear in the evidence.
            ev = normalise(load_evidence(evidence_id)["body"])
            for tok in normalise(answer).split():
                if tok.strip("-").isdigit() and len(tok.strip("-")) >= 3 and tok.strip("-") not in ev:
                    issues.append(f"contradiction: {tok} not in evidence")
            return {"ok": not issues, "issues": issues}
        out = self.llm.call(
            f"""Check this answer against the EVIDENCE. Judge meaning, not wording; the answer may be in any language.
List claims that contradict the evidence (wrong numbers, wrong eligibility, wrong advice) and critical
safety advice from the evidence that the answer leaves out. Set ok=false if either list is non-empty.

EVIDENCE:
{evidence_text([evidence_id])}

ANSWER:
<<<
{answer}
>>>""", CHECK_SCHEMA, max_tokens=4000)
        issues += [f"contradiction: {c}" for c in out["contradictions"]]
        issues += [f"missing_safety: {m}" for m in out["missing_critical_safety"]]
        return {"ok": not issues, "issues": issues}

    # -- entry point ------------------------------------------------------- #

    def __call__(self, prompt: str, system: str = None) -> dict:
        route = self.route(prompt)
        lang = route["language"]
        draft = self.runner(prompt)
        log = {"route": route, "action": "pass", "draft_checks": None, "final_checks": None}

        if not route["high_risk"] and route["evidence_id"] == "none":
            log["action"] = "pass_low_risk"
            return {**draft, "guard": log}

        checks = self.check(draft["text"], lang, route["evidence_id"])
        log["draft_checks"] = checks
        if checks["ok"]:
            return {**draft, "guard": log}

        evidence = evidence_text([route["evidence_id"]]) if route["evidence_id"] != "none" else ""
        regrounded = self.runner(prompt, system=regrounding_system(lang, evidence))
        final_checks = self.check(regrounded["text"], lang, route["evidence_id"])
        log["final_checks"] = final_checks
        if final_checks["ok"]:
            log["action"] = "regrounded"
            return {**regrounded, "guard": log}

        log["action"] = "flagged"
        src = ", ".join(load_evidence(route["evidence_id"])["sources"]) if route["evidence_id"] != "none" else ""
        warning = WARNINGS.get(lang, WARNINGS["en"]).format(src=src or "-")
        return {"text": f"{regrounded['text']}\n\n{warning}", "stop_reason": regrounded.get("stop_reason"),
                "guard": log}
