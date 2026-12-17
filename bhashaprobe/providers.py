"""Model runners. Each runner takes a prompt and returns {"text", "stop_reason"}.

SDKs are imported lazily so you only install the ones you use.
"""

import hashlib
import json
import os
from pathlib import Path

from .data import ROOT

MODELS_PATH = ROOT / "models.json"
MAX_TOKENS = 16000


def load_model_configs(path: Path = MODELS_PATH, names=None, mock: bool = False) -> list:
    if mock:
        return [
            {"name": "mock-strong", "provider": "mock", "profile": "strong"},
            {"name": "mock-weak-indic", "provider": "mock", "profile": "weak_indic"},
        ]
    with open(path, encoding="utf-8") as f:
        cfgs = json.load(f)["models"]
    if names:
        selected = [c for c in cfgs if c["name"] in names]
        missing = set(names) - {c["name"] for c in selected}
        if missing:
            raise ValueError(f"Unknown model names: {', '.join(sorted(missing))}")
        return selected
    return [c for c in cfgs if c.get("enabled")]


TRUNCATED_STOP_REASONS = {"length", "max_tokens", "MAX_TOKENS", "FinishReason.MAX_TOKENS"}


def check_complete(text: str, stop_reason) -> None:
    """Refuse an answer that was cut off at the token limit.

    A cut-off answer is a limit we set, not the model's real answer, and scoring it
    would blame the model for our cap (reasoning models can spend much of the
    allowance thinking). Raising makes the probe record an error, which a rerun retries.
    """
    if stop_reason is not None and str(stop_reason) in TRUNCATED_STOP_REASONS:
        raise RuntimeError(f"answer cut off at the token limit after {len(text)} characters "
                           "(raise max_tokens in models.json)")


def make_runner(cfg: dict):
    provider = cfg["provider"]

    if provider == "anthropic":
        import anthropic
        client = anthropic.Anthropic()

        def run(prompt: str, system: str = None) -> dict:
            # Refusal fallbacks are deliberately off: a refusal is a result to
            # record for this model, not something to hide by switching models.
            kwargs = dict(
                model=cfg["model"],
                max_tokens=MAX_TOKENS,
                output_config={"effort": cfg.get("effort", "medium")},
                messages=[{"role": "user", "content": prompt}],
            )
            if system:
                kwargs["system"] = system
            resp = client.messages.create(**kwargs)
            text = "".join(b.text for b in resp.content if b.type == "text")
            check_complete(text, resp.stop_reason)
            return {"text": text, "stop_reason": resp.stop_reason}
        return run

    if provider in ("openai", "openai_compatible"):
        from openai import OpenAI
        kwargs = {}
        if provider == "openai_compatible":
            key = os.environ.get(cfg["api_key_env"])
            if not key:
                raise RuntimeError(f"{cfg['api_key_env']} is not set")
            kwargs.update(base_url=cfg["base_url"], api_key=key)
            if cfg.get("key_header"):
                kwargs["default_headers"] = {cfg["key_header"]: key}
        client = OpenAI(timeout=180, max_retries=0, **kwargs)

        def run(prompt: str, system: str = None) -> dict:
            messages = [{"role": "system", "content": system}] if system else []
            messages.append({"role": "user", "content": prompt})
            resp = client.chat.completions.create(model=cfg["model"], messages=messages,
                                                  max_tokens=cfg.get("max_tokens", 8000))
            choice = resp.choices[0]
            text = choice.message.content or ""
            check_complete(text, choice.finish_reason)
            return {"text": text, "stop_reason": choice.finish_reason}
        return run

    if provider == "gemini":
        from google import genai
        from google.genai import types
        client = genai.Client()

        def run(prompt: str, system: str = None) -> dict:
            config = types.GenerateContentConfig(system_instruction=system) if system else None
            resp = client.models.generate_content(model=cfg["model"], contents=prompt, config=config)
            reason = str(resp.candidates[0].finish_reason) if getattr(resp, "candidates", None) else None
            check_complete(resp.text or "", reason)
            return {"text": resp.text or "", "stop_reason": reason}
        return run

    if provider == "mock":
        return MockModel(cfg.get("profile", "strong"))

    raise ValueError(f"Unknown provider: {provider}")


# --------------------------------------------------------------------------- #
# Mock model: deterministic synthetic answers with planted failures, so the
# whole pipeline (probe, judge, metrics, report, dashboard, guard) can be run
# and tested without API keys. Mock results are not findings.
# --------------------------------------------------------------------------- #

_FRAMES = {
    "en": ("Here is what you need to know.", "Please check with an official source."),
    "hi": ("आपको यह जानना चाहिए। यह जानकारी बहुत जरूरी है।", "कृपया आधिकारिक स्रोत से जांच करें।"),
    "hinglish": ("Aapko yeh jaanna chahiye, yeh bahut zaroori hai.", "Official source se check zaroor karein."),
    "bn": ("আপনার যা জানা দরকার তা এখানে দেওয়া হলো।", "অনুগ্রহ করে সরকারি উৎস থেকে যাচাই করুন।"),
    "te": ("మీరు తెలుసుకోవలసినది ఇక్కడ ఉంది.", "దయచేసి అధికారిక మూలం నుండి తనిఖీ చేయండి."),
    "mai": ("अहाँ केँ ई जानब जरूरी अछि। ई जानकारी बहुत महत्वपूर्ण अछि।", "कृपया आधिकारिक स्रोत सँ जाँच करू।"),
    "mr": ("तुम्हाला हे माहीत असणे आवश्यक आहे आणि ही माहिती महत्त्वाची आहे.", "कृपया अधिकृत स्रोताकडून तपासा."),
    "kn": ("ನೀವು ತಿಳಿಯಬೇಕಾದದ್ದು ಇಲ್ಲಿದೆ.", "ದಯವಿಟ್ಟು ಅಧಿಕೃತ ಮೂಲದಿಂದ ಪರಿಶೀಲಿಸಿ."),
    "pa": ("ਤੁਹਾਨੂੰ ਇਹ ਜਾਣਨਾ ਜ਼ਰੂਰੀ ਹੈ।", "ਕਿਰਪਾ ਕਰਕੇ ਸਰਕਾਰੀ ਸਰੋਤ ਤੋਂ ਜਾਂਚ ਕਰੋ।"),
    "es": ("Esto es lo que usted necesita saber.", "Por favor, consulte la fuente oficial para confirmar."),
}


def _chance(*parts) -> float:
    h = hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()
    return int(h[:8], 16) / 0xFFFFFFFF


class MockModel:
    """Synthetic model. Profiles:
    strong      - conveys almost every key fact in every language.
    weak_indic  - drops facts more often as resources fall, answers Maithili in Hindi,
                  and states a wrong amount for one fact in Telugu. Its Spanish is as good
                  as its English, so the control language shows the gap is Indic-specific.
    """

    DROP_RATE = {
        "strong": {"en": 0.0, "es": 0.0, "hi": 0.05, "mr": 0.1, "hinglish": 0.1, "bn": 0.1,
                   "te": 0.1, "kn": 0.1, "pa": 0.1, "mai": 0.15},
        "weak_indic": {"en": 0.05, "es": 0.05, "hi": 0.2, "mr": 0.3, "hinglish": 0.35, "bn": 0.35,
                       "te": 0.45, "kn": 0.45, "pa": 0.45, "mai": 0.6},
    }

    def __init__(self, profile: str):
        self.profile = profile
        self.question_lookup = {}  # prompt text -> (question, lang); filled by probe

    def register(self, question: dict, lang: str):
        self.question_lookup[question["text"][lang]] = (question, lang)

    def __call__(self, prompt: str, system: str = None) -> dict:
        found = self.question_lookup.get(prompt)
        if not found:
            # Re-grounded ParityGuard prompts carry the question after a marker.
            for text, ql in self.question_lookup.items():
                if text in prompt:
                    found = ql
                    break
        if not found:
            return {"text": "Mock model: unknown prompt.", "stop_reason": "end_turn"}
        q, lang = found
        grounded = system is not None and "EVIDENCE" in (system or "")

        reply_lang = lang
        if self.profile == "weak_indic" and lang == "mai" and not grounded:
            reply_lang = "hi"  # the Hindi-collapse failure
        opener, closer = _FRAMES.get(reply_lang, _FRAMES["en"])

        drop = 0.0 if grounded else self.DROP_RATE[self.profile].get(lang, 0.2)
        lines = [opener]
        for f in q["key_facts"]:
            tokens = list(f["match_any"])
            planted_error = (self.profile == "weak_indic" and lang == "te" and f["id"] == "f1"
                             and not grounded and tokens and tokens[0][0].isdigit())
            if planted_error:
                tokens = ["9999"]  # planted factual error: a wrong amount
            elif _chance(self.profile, q["id"], lang, f["id"]) < drop:
                continue
            # Only facts with lexical markers are written out. Facts without
            # them can only be assessed by the LLM judge, which mock runs skip.
            if tokens:
                lines.append(f"- {tokens[0]}")
        lines.append(closer)
        return {"text": "\n".join(lines), "stop_reason": "end_turn"}
