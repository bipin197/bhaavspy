"""
Model connector: lets the digest agent run on any chat model that supports tool
calling, chosen by settings instead of code.

    BHAAVSPY_PROVIDER  anthropic (default) | openai
    BHAAVSPY_MODEL     model ID, or the deployment name on Azure
    BHAAVSPY_BASE_URL  openai only: the provider's OpenAI-compatible base URL
                       (default https://api.openai.com/v1)
    BHAAVSPY_API_KEY   openai only: the provider's key

"anthropic" talks to Claude through the official Anthropic SDK: Anthropic's API
(ANTHROPIC_API_KEY), or Claude on Microsoft Foundry when ANTHROPIC_FOUNDRY_RESOURCE
and ANTHROPIC_FOUNDRY_API_KEY are set.
"openai" talks to any OpenAI-compatible Chat Completions endpoint, e.g.
  Azure Foundry / Azure OpenAI  https://<resource>.openai.azure.com/openai/v1
  OpenRouter                    https://openrouter.ai/api/v1
  OpenAI                        https://api.openai.com/v1

Each conversation keeps its history in the provider's own format, so nothing is
translated back and forth. Tools are described once, provider-neutrally:
    {"name": ..., "description": ..., "parameters": <JSON schema>}
"""
import json
import os
from dataclasses import dataclass, field

import requests

DEFAULT_MODELS = {"anthropic": "claude-sonnet-5-5", "openai": "gpt-4.1-mini"}


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict


@dataclass
class Reply:
    text: str
    tool_calls: list = field(default_factory=list)
    stop: str = "end"          # end | tool | max_tokens | refusal
    tokens_in: int = 0
    tokens_out: int = 0


def settings():
    provider = (os.getenv("BHAAVSPY_PROVIDER") or "anthropic").strip().lower()
    if provider not in DEFAULT_MODELS:
        raise ValueError(f"BHAAVSPY_PROVIDER must be one of {sorted(DEFAULT_MODELS)}, not {provider!r}")
    model = (os.getenv("BHAAVSPY_MODEL") or "").strip() or DEFAULT_MODELS[provider]
    return provider, model


def conversation(system, tools, max_tokens=4000):
    provider, model = settings()
    if provider == "anthropic":
        return AnthropicConversation(model, system, tools, max_tokens)
    return OpenAICompatibleConversation(model, system, tools, max_tokens)


# ── Claude (Anthropic API or Microsoft Foundry) ──────────────────────────────
class AnthropicConversation:
    EFFORT = "medium"          # reasoning depth; a short digest doesn't need "high"

    def __init__(self, model, system, tools, max_tokens):
        import anthropic
        if os.getenv("ANTHROPIC_FOUNDRY_RESOURCE") or os.getenv("ANTHROPIC_FOUNDRY_BASE_URL"):
            self.client = anthropic.AnthropicFoundry()     # reads ANTHROPIC_FOUNDRY_* settings
        else:
            self.client = anthropic.Anthropic()            # reads ANTHROPIC_API_KEY
        self.model, self.system, self.max_tokens = model, system, max_tokens
        self.tools = [{"name": t["name"], "description": t["description"],
                       "input_schema": t["parameters"]} for t in tools]
        self.messages = []
        self.label = f"anthropic/{model}"

    def ask(self, text):
        self.messages.append({"role": "user", "content": text})
        return self._call()

    def tool_results(self, results):            # results: [(ToolCall, json_string)]
        self.messages.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": call.id, "content": out} for call, out in results]})
        return self._call()

    def _call(self):
        resp = self.client.messages.create(
            model=self.model, max_tokens=self.max_tokens, system=self.system,
            tools=self.tools, messages=self.messages,
            output_config={"effort": self.EFFORT},
        )
        self.messages.append({"role": "assistant", "content": resp.content})   # kept unchanged
        u = resp.usage
        stop = {"tool_use": "tool", "max_tokens": "max_tokens", "refusal": "refusal"}.get(resp.stop_reason, "end")
        return Reply(
            text="".join(b.text for b in resp.content if b.type == "text").strip(),
            tool_calls=[ToolCall(b.id, b.name, dict(b.input)) for b in resp.content if b.type == "tool_use"],
            stop=stop,
            tokens_in=u.input_tokens + (u.cache_read_input_tokens or 0) + (u.cache_creation_input_tokens or 0),
            tokens_out=u.output_tokens,
        )


# ── any OpenAI-compatible Chat Completions endpoint ─────────────────────────
class OpenAICompatibleConversation:
    TIMEOUT = (10, 120)

    def __init__(self, model, system, tools, max_tokens):
        self.base = (os.getenv("BHAAVSPY_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
        key = os.getenv("BHAAVSPY_API_KEY") or ""
        if not key:
            raise ValueError("BHAAVSPY_API_KEY is not set (needed for BHAAVSPY_PROVIDER=openai)")
        # Azure accepts its keys in an "api-key" header; everyone else uses a bearer token.
        self.headers = {"Content-Type": "application/json"}
        if ".azure.com" in self.base:
            self.headers["api-key"] = key
        else:
            self.headers["Authorization"] = f"Bearer {key}"
        self.model, self.max_tokens = model, max_tokens
        self.tools = [{"type": "function", "function": t} for t in tools]
        self.messages = [{"role": "system", "content": system}]
        self.label = f"openai-compatible/{model} @ {self.base}"

    def ask(self, text):
        self.messages.append({"role": "user", "content": text})
        return self._call()

    def tool_results(self, results):
        for call, out in results:
            self.messages.append({"role": "tool", "tool_call_id": call.id, "content": out})
        return self._call()

    def _call(self):
        resp = requests.post(f"{self.base}/chat/completions", headers=self.headers, timeout=self.TIMEOUT,
                             json={"model": self.model, "messages": self.messages, "tools": self.tools,
                                   "max_completion_tokens": self.max_tokens})
        if resp.status_code >= 400:
            raise RuntimeError(f"{self.label}: HTTP {resp.status_code}: {resp.text[:300]}")
        data = resp.json()
        choice = (data.get("choices") or [{}])[0]
        msg = choice.get("message") or {}
        # Keep the assistant turn as sent back (including its tool calls) for the next request.
        self.messages.append({k: v for k, v in msg.items() if k in ("role", "content", "tool_calls")})
        calls = []
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function") or {}
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {"__invalid_json__": fn.get("arguments")}
            calls.append(ToolCall(tc.get("id", ""), fn.get("name", ""), args))
        finish = choice.get("finish_reason")
        stop = ("tool" if calls else
                "max_tokens" if finish == "length" else
                "refusal" if finish == "content_filter" else "end")
        usage = data.get("usage") or {}
        return Reply(text=(msg.get("content") or "").strip(), tool_calls=calls, stop=stop,
                     tokens_in=usage.get("prompt_tokens", 0), tokens_out=usage.get("completion_tokens", 0))
