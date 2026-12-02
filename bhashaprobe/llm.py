"""Small helper for structured (JSON-schema) calls to Claude.

Used by the judge, the question generator and ParityGuard's checks.
"""

import json

DEFAULT_JUDGE_MODEL = "claude-opus-5-5"


class StructuredLLM:
    def __init__(self, model: str = DEFAULT_JUDGE_MODEL, effort: str = "medium"):
        import anthropic  # imported here so mock runs need no SDK
        self.client = anthropic.Anthropic()
        self.model = model
        self.effort = effort

    def call(self, prompt: str, schema: dict, system: str = None, max_tokens: int = 16000) -> dict:
        kwargs = dict(
            model=self.model,
            max_tokens=max_tokens,
            output_config={"effort": self.effort, "format": {"type": "json_schema", "schema": schema}},
            messages=[{"role": "user", "content": prompt}],
        )
        if system:
            kwargs["system"] = system
        resp = self.client.messages.create(**kwargs)
        if resp.stop_reason == "refusal":
            raise RuntimeError("The model declined this request (stop_reason=refusal)")
        if resp.stop_reason == "max_tokens":
            raise RuntimeError("Output hit max_tokens before the JSON was complete")
        text = next(b.text for b in resp.content if b.type == "text")
        return json.loads(text)
