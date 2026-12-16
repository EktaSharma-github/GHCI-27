"""Structured (JSON) calls to an LLM, for the judge, the question generator and
ParityGuard's checks.

The model is named by a spec:
  - a name from models.json (its "judges" or "models" list), such as "mistral-judge"
    or "gemini-judge": the entry says which provider, model ID and API key to use;
  - or a Claude model ID, such as "claude-opus-5-5".

Providers:
  anthropic          Claude, with native JSON-schema output (paid).
  gemini             Google Gemini via google-genai (free tier available).
  openai / openai_compatible
                     OpenAI, or any OpenAI-compatible API: Mistral, Groq, OpenRouter,
                     Sarvam (several have free tiers).

Free tiers have low rate limits, so calls that are rate-limited (HTTP 429) are
retried with backoff. Non-Anthropic answers are checked against the schema; if one
doesn't fit, the model is asked once more with the problem explained.
"""

import json
import os
import random
import re
import time

from .providers import MODELS_PATH

DEFAULT_JUDGE_MODEL = "claude-opus-5-5"
MAX_RATE_LIMIT_RETRIES = 4


# --------------------------------------------------------------------------- #
# Model specs
# --------------------------------------------------------------------------- #

def load_llm_configs(path=MODELS_PATH) -> dict:
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    cfgs = {c["name"]: c for c in data.get("models", [])}
    cfgs.update({c["name"]: c for c in data.get("judges", [])})
    return cfgs


def default_llm(role: str, fallback: str, path=MODELS_PATH) -> str:
    """The model for a role ("judge", "guard" or "generate"): models.json "defaults", else fallback."""
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8")).get("defaults", {}).get(role) or fallback
    return fallback


def resolve_spec(spec: str, path=MODELS_PATH) -> dict:
    cfgs = load_llm_configs(path)
    if spec in cfgs:
        return dict(cfgs[spec])
    if spec.startswith("claude"):
        return {"name": spec, "provider": "anthropic", "model": spec, "family": "anthropic"}
    raise ValueError(f"Unknown model {spec!r}: add it to the 'judges' list in models.json, "
                     f"or use a Claude model ID")


def model_family(cfg: dict) -> str:
    """Who makes the model, to spot a judge marking its own family's answers."""
    if cfg.get("family"):
        return cfg["family"]
    p = cfg.get("provider")
    if p in ("anthropic", "gemini", "openai"):
        return {"anthropic": "anthropic", "gemini": "google", "openai": "openai"}[p]
    return cfg.get("model", "").split("/")[0].split("-")[0].lower()


# --------------------------------------------------------------------------- #
# Schema checking (the subset of JSON Schema our schemas use)
# --------------------------------------------------------------------------- #

_TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}


def schema_errors(value, schema: dict, path: str = "$") -> list:
    errors = []
    types = schema.get("type")
    if types:
        types = types if isinstance(types, list) else [types]
        ok = False
        for t in types:
            if t == "integer":
                ok |= isinstance(value, int) and not isinstance(value, bool)
            elif t == "number":
                ok |= isinstance(value, (int, float)) and not isinstance(value, bool)
            else:
                ok |= isinstance(value, _TYPES[t])
        if not ok:
            return [f"{path}: expected {'/'.join(types)}"]
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: {value!r} is not one of {schema['enum']}")
    if isinstance(value, dict):
        for k in schema.get("required", []):
            if k not in value:
                errors.append(f"{path}: missing {k!r}")
        for k, sub in schema.get("properties", {}).items():
            if k in value:
                errors += schema_errors(value[k], sub, f"{path}.{k}")
    if isinstance(value, list) and "items" in schema:
        for i, item in enumerate(value):
            errors += schema_errors(item, schema["items"], f"{path}[{i}]")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path}: below {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{path}: above {schema['maximum']}")
    return errors


def parse_json(text: str):
    text = (text or "").strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if m:
        text = m.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end > start:
            return json.loads(text[start:end + 1])
        raise


def _strip_for_provider(schema):
    """Gemini's schema support is partial: drop keys it may reject."""
    if isinstance(schema, dict):
        return {k: _strip_for_provider(v) for k, v in schema.items() if k not in ("additionalProperties",)}
    if isinstance(schema, list):
        return [_strip_for_provider(v) for v in schema]
    return schema


# --------------------------------------------------------------------------- #
# Rate limits
# --------------------------------------------------------------------------- #

RETRYABLE_CODES = {429, 500, 502, 503, 504}


def is_rate_limit(e: Exception) -> bool:
    """Rate limits and temporary server trouble (free tiers are often 'overloaded')."""
    code = getattr(e, "status_code", None) or getattr(e, "code", None) or getattr(e, "status", None)
    if "Request too large" in str(e):
        return False
    if code in RETRYABLE_CODES or str(code) in {str(c) for c in RETRYABLE_CODES} | {"RESOURCE_EXHAUSTED",
                                                                                      "UNAVAILABLE"}:
        return True
    s = str(e)
    if "Request too large" in s:  # permanent for this request: retrying won't help
        return False
    return ("Error code: 429" in s or "Error code: 503" in s or "RESOURCE_EXHAUSTED" in s
            or "rate limit" in s.lower() or "overloaded" in s.lower())


def with_backoff(fn, retries: int = MAX_RATE_LIMIT_RETRIES, base: float = 5.0, sleep=time.sleep):
    for attempt in range(retries + 1):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001 - provider SDKs raise different types
            if not is_rate_limit(e) or attempt == retries:
                raise
            sleep(min(120.0, base * 2 ** attempt) * (1 + random.random() * 0.2))


# --------------------------------------------------------------------------- #
# Backends
# --------------------------------------------------------------------------- #

JSON_INSTRUCTIONS = """

Reply with one JSON object only, no other text, matching this JSON Schema:
{schema}"""


class StructuredLLM:
    """call(prompt, schema, system, max_tokens) -> dict matching the schema."""

    def __init__(self, spec: str = DEFAULT_JUDGE_MODEL, effort: str = "medium", models_path=MODELS_PATH):
        self.cfg = resolve_spec(spec, models_path)
        self.spec = spec
        self.model = self.cfg["model"]
        self.provider = self.cfg["provider"]
        self.family = model_family(self.cfg)
        self.effort = self.cfg.get("effort", effort)
        self._client = None

    # -- clients ------------------------------------------------------------ #

    def _get_client(self):
        if self._client is not None:
            return self._client
        if self.provider == "anthropic":
            import anthropic
            self._client = anthropic.Anthropic()
        elif self.provider == "gemini":
            from google import genai
            self._client = genai.Client()
        elif self.provider in ("openai", "openai_compatible"):
            from openai import OpenAI
            kwargs = {}
            if self.provider == "openai_compatible":
                key = os.environ.get(self.cfg["api_key_env"])
                if not key:
                    raise RuntimeError(f"{self.cfg['api_key_env']} is not set")
                kwargs.update(base_url=self.cfg["base_url"], api_key=key)
                if self.cfg.get("key_header"):
                    kwargs["default_headers"] = {self.cfg["key_header"]: key}
            self._client = OpenAI(timeout=180, max_retries=0, **kwargs)
        else:
            raise ValueError(f"Provider {self.provider!r} can't be used for structured calls")
        return self._client

    # -- calls ------------------------------------------------------------- #

    def call(self, prompt: str, schema: dict, system: str = None, max_tokens: int = 16000) -> dict:
        # Free tiers count the requested output room against a per-minute token budget,
        # so a model can cap it (models.json: max_output_tokens).
        max_tokens = min(max_tokens, self.cfg.get("max_output_tokens", max_tokens))
        if self.provider == "anthropic":
            return with_backoff(lambda: self._anthropic(prompt, schema, system, max_tokens))
        full_prompt = prompt + JSON_INSTRUCTIONS.format(schema=json.dumps(schema, ensure_ascii=False))
        text = with_backoff(lambda: self._raw(full_prompt, schema, system, max_tokens))
        try:
            out = parse_json(text)
            errors = schema_errors(out, schema)
        except (json.JSONDecodeError, ValueError) as e:
            out, errors = None, [f"not valid JSON ({e})"]
        if not errors:
            return out
        retry = (full_prompt + "\n\nYour previous reply did not fit the schema:\n- "
                 + "\n- ".join(errors[:10]) + "\nReply again with corrected JSON only.")
        text = with_backoff(lambda: self._raw(retry, schema, system, max_tokens))
        out = parse_json(text)
        errors = schema_errors(out, schema)
        if errors:
            raise RuntimeError("Model output did not fit the schema: " + "; ".join(errors[:5]))
        return out

    def _anthropic(self, prompt, schema, system, max_tokens) -> dict:
        kwargs = dict(
            model=self.model,
            max_tokens=max_tokens,
            output_config={"effort": self.effort, "format": {"type": "json_schema", "schema": schema}},
            messages=[{"role": "user", "content": prompt}],
        )
        if system:
            kwargs["system"] = system
        resp = self._get_client().messages.create(**kwargs)
        if resp.stop_reason == "refusal":
            raise RuntimeError("The model declined this request (stop_reason=refusal)")
        if resp.stop_reason == "max_tokens":
            raise RuntimeError("Output hit max_tokens before the JSON was complete")
        text = next(b.text for b in resp.content if b.type == "text")
        return json.loads(text)

    def _raw(self, prompt, schema, system, max_tokens) -> str:
        client = self._get_client()
        if self.provider == "gemini":
            from google.genai import types
            base = dict(system_instruction=system, max_output_tokens=max_tokens,
                        response_mime_type="application/json", temperature=0)
            try:
                config = types.GenerateContentConfig(**base, response_json_schema=_strip_for_provider(schema))
            except (TypeError, ValueError):  # older SDKs: JSON mode only, schema is in the prompt
                config = types.GenerateContentConfig(**base)
            resp = client.models.generate_content(model=self.model, contents=prompt, config=config)
            return resp.text or ""

        messages = [{"role": "system", "content": system}] if system else []
        messages.append({"role": "user", "content": prompt})
        kwargs = dict(model=self.model, messages=messages, max_tokens=max_tokens, temperature=0)
        mode = self.cfg.get("json_mode", "json_object")
        if mode == "json_schema":
            kwargs["response_format"] = {"type": "json_schema",
                                         "json_schema": {"name": "output", "schema": schema}}
        elif mode == "json_object":
            kwargs["response_format"] = {"type": "json_object"}
        resp = client.chat.completions.create(**kwargs)
        choice = resp.choices[0]
        if choice.finish_reason == "length":
            raise RuntimeError("Output hit max_tokens before the JSON was complete")
        return choice.message.content or ""
