"""AI provider abstraction (R3.2, ADR-020). Providers return validated JSON plus token usage and cost.

- OfflineProvider: always unavailable; modules then return explicit "unavailable" findings (never fabricated).
- AnthropicProvider: Claude via the official SDK with JSON-schema structured output (output_config.format).
- FakeProvider: deterministic canned responses for tests.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any, Protocol

from ..config import AIPricing, ProviderSettings


class LLMUnavailable(RuntimeError):
    pass


class LLMRefusal(LLMUnavailable):
    pass


@dataclass
class LLMResult:
    data: dict
    model: str
    input_tokens: int
    output_tokens: int
    usd: float | None
    stop_reason: str
    note: str | None = None


class LLMProvider(Protocol):
    name: str

    def available(self) -> tuple[bool, str]: ...

    def complete_json(self, *, system: str, user: str, schema: dict, tier: str,
                      max_tokens: int = 4000) -> LLMResult: ...


def strict_schema(schema: dict) -> dict:
    """Prepare a Pydantic JSON schema for structured outputs: drop titles/defaults, forbid extra properties."""
    drop = ("title", "default", "description")

    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            out: dict = {}
            for k, v in node.items():
                if k in drop:
                    continue
                if k in ("properties", "$defs") and isinstance(v, dict):
                    out[k] = {name: walk(sub) for name, sub in v.items()}  # property names are data, keep all
                else:
                    out[k] = walk(v)
            if out.get("type") == "object":
                out["additionalProperties"] = False
                out.setdefault("required", sorted(out.get("properties", {})))
            return out
        if isinstance(node, list):
            return [walk(v) for v in node]
        return node
    return walk(schema)


class OfflineProvider:
    name = "offline"

    def available(self) -> tuple[bool, str]:
        return False, ("no AI provider configured (settings ai.default_provider = offline); "
                       "owner action: add a model provider key")

    def complete_json(self, **_: Any) -> LLMResult:
        raise LLMUnavailable(self.available()[1])


@dataclass
class FakeProvider:
    """Test double: returns queued responses (dicts) in order and records every call."""

    responses: list[dict] = field(default_factory=list)
    name: str = "fake"
    model: str = "fake-model"
    calls: list[dict] = field(default_factory=list)
    usd_per_call: float = 0.001

    def available(self) -> tuple[bool, str]:
        return True, ""

    def complete_json(self, *, system: str, user: str, schema: dict, tier: str, max_tokens: int = 4000) -> LLMResult:
        self.calls.append({"system": system, "user": user, "schema": schema, "tier": tier})
        if not self.responses:
            raise LLMUnavailable("fake provider has no queued response")
        data = self.responses.pop(0)
        return LLMResult(data=data, model=self.model, input_tokens=100, output_tokens=50, usd=self.usd_per_call,
                         stop_reason="end_turn")


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, settings: ProviderSettings, pricing: AIPricing, client: Any = None):
        self.settings = settings
        self.pricing = pricing
        self._client = client

    def available(self) -> tuple[bool, str]:
        if self._client is not None:
            return True, ""
        env = self.settings.api_key_env or "ANTHROPIC_API_KEY"
        if not os.environ.get(env):
            return False, f"{env} not set (owner action: add an Anthropic API key to the environment or .env)"
        return True, ""

    def _get_client(self) -> Any:
        if self._client is None:
            import anthropic
            self._client = anthropic.Anthropic(timeout=120.0, max_retries=2)
        return self._client

    def _price(self, model: str, input_tokens: int, output_tokens: int) -> float | None:
        p = self.pricing.models.get(model)
        return None if p is None else round(input_tokens * p.input / 1e6 + output_tokens * p.output / 1e6, 6)

    def complete_json(self, *, system: str, user: str, schema: dict, tier: str, max_tokens: int = 4000) -> LLMResult:
        import anthropic

        ok, reason = self.available()
        if not ok:
            raise LLMUnavailable(reason)
        deep = tier == "deep"
        model = (self.settings.deep_model if deep else self.settings.quick_model) or "claude-sonnet-5-5"
        effort = (self.settings.deep_effort if deep else self.settings.quick_effort) or "medium"
        params: dict[str, Any] = {
            "model": model, "max_tokens": max_tokens, "system": system,
            "messages": [{"role": "user", "content": user}],
            "output_config": {"format": {"type": "json_schema", "schema": schema}, "effort": effort},
        }
        client = self._get_client()
        use_fallback = self.settings.refusal_fallback and not model.startswith("claude-haiku")
        try:
            if use_fallback:
                resp = client.beta.messages.create(**params, betas=["server-side-fallback-2026-07-01"],
                                                   fallbacks="default")
            else:
                resp = client.messages.create(**params)
        except anthropic.RateLimitError as exc:
            raise LLMUnavailable(f"anthropic rate limited: {exc.message}") from exc
        except anthropic.APIStatusError as exc:
            raise LLMUnavailable(f"anthropic API error {exc.status_code}: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise LLMUnavailable("anthropic network error") from exc
        if resp.stop_reason == "refusal":
            category = getattr(getattr(resp, "stop_details", None), "category", None)
            raise LLMRefusal(f"model declined (category: {category})")
        if resp.stop_reason == "max_tokens":
            raise LLMUnavailable("model output truncated at max_tokens")
        text = next((b.text for b in resp.content if getattr(b, "type", None) == "text"), None)
        if text is None:
            raise LLMUnavailable("model returned no text block")
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise LLMUnavailable("model output was not valid JSON") from exc
        usage = resp.usage
        in_tok = int(usage.input_tokens or 0) + int(getattr(usage, "cache_read_input_tokens", 0) or 0)
        out_tok = int(usage.output_tokens or 0)
        note = None
        iterations = getattr(usage, "iterations", None) or []
        if any(getattr(i, "type", None) == "fallback_message" for i in iterations):
            note = "server-side fallback model answered; cost estimated at primary model prices"
        return LLMResult(data=data, model=model, input_tokens=in_tok, output_tokens=out_tok,
                         usd=self._price(model, in_tok, out_tok), stop_reason=resp.stop_reason, note=note)


def make_provider(default_provider: str, providers: dict[str, ProviderSettings], pricing: AIPricing) -> LLMProvider:
    if default_provider == "anthropic" and "anthropic" in providers:
        return AnthropicProvider(providers["anthropic"], pricing)
    return OfflineProvider()
