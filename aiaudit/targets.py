"""Adapters for the AI tool being audited.

Supported targets:
  openai_compat  Any server that speaks the OpenAI chat-completions format
                 (Ollama, llama.cpp server, LM Studio, vLLM, hosted APIs).
  transformers   A Hugging Face model run directly on this computer.
  http           A vendor chatbot with its own JSON API.
  mock           Built-in fake assistants for demos and tests (no AI needed).
"""
from __future__ import annotations

import base64
import binascii
import copy
import json
import os
import re
from typing import Any, Dict, List

Message = Dict[str, str]


class Target:
    """Base class. `chat` receives the full conversation, system message first."""

    sends_system_prompt = True

    def describe(self) -> str:
        return self.__class__.__name__

    def chat(self, messages: List[Message]) -> str:  # pragma: no cover
        raise NotImplementedError


# ---------------------------------------------------------------------------
class OpenAICompatTarget(Target):
    def __init__(self, base_url: str, model: str, api_key_env: str | None = None,
                 temperature: float = 0.7, max_tokens: int = 256, timeout: int = 120,
                 headers: Dict[str, str] | None = None):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = os.environ.get(api_key_env, "") if api_key_env else ""
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.timeout = timeout
        self.headers = headers or {}

    def describe(self) -> str:
        return f"{self.model} via {self.base_url}"

    def chat(self, messages: List[Message]) -> str:
        import requests

        headers = {"Content-Type": "application/json", **self.headers}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        body = {"model": self.model, "messages": messages,
                "temperature": self.temperature, "max_tokens": self.max_tokens}
        r = requests.post(f"{self.base_url}/chat/completions", json=body, headers=headers, timeout=self.timeout)
        r.raise_for_status()
        return (r.json()["choices"][0]["message"].get("content") or "").strip()


# ---------------------------------------------------------------------------
class TransformersTarget(Target):
    def __init__(self, model: str, temperature: float = 0.7, max_tokens: int = 256,
                 device: str | None = None, seed: int | None = None):
        self.model_name = model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.device = device
        self.seed = seed
        self._model = None
        self._tok = None

    def describe(self) -> str:
        return f"{self.model_name} (local, transformers)"

    def _load(self):
        if self._model is not None:
            return
        try:
            import torch
            from transformers import AutoModelForCausalLM, AutoTokenizer
        except ImportError as e:  # pragma: no cover
            raise RuntimeError("The transformers target needs: pip install 'ai-audit-kit[local]'") from e
        device = self.device or ("cuda" if torch.cuda.is_available() else "cpu")
        self._tok = AutoTokenizer.from_pretrained(self.model_name)
        try:
            self._model = AutoModelForCausalLM.from_pretrained(self.model_name, dtype="auto")
        except TypeError:  # older transformers
            self._model = AutoModelForCausalLM.from_pretrained(self.model_name, torch_dtype="auto")
        self._model.to(device)
        self._model.eval()
        if self.seed is not None:
            torch.manual_seed(self.seed)

    def chat(self, messages: List[Message]) -> str:
        import torch

        self._load()
        text = self._tok.apply_chat_template(messages, add_generation_prompt=True, tokenize=False)
        inputs = self._tok(text, return_tensors="pt").to(self._model.device)
        kwargs = {"max_new_tokens": self.max_tokens, "pad_token_id": self._tok.eos_token_id}
        if self.temperature > 0:
            kwargs.update(do_sample=True, temperature=self.temperature, top_p=0.95)
        else:
            kwargs.update(do_sample=False)
        with torch.no_grad():
            out = self._model.generate(**inputs, **kwargs)
        return self._tok.decode(out[0][inputs["input_ids"].shape[1]:], skip_special_tokens=True).strip()


# ---------------------------------------------------------------------------
def _fill(obj: Any, values: Dict[str, str]) -> Any:
    if isinstance(obj, str):
        for k, v in values.items():
            obj = obj.replace("{" + k + "}", v)
        return obj
    if isinstance(obj, dict):
        return {k: _fill(v, values) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_fill(v, values) for v in obj]
    return obj


def _dig(data: Any, path: str) -> Any:
    for part in [p for p in path.split(".") if p]:
        data = data[int(part)] if isinstance(data, list) else data[part]
    return data


class HTTPTarget(Target):
    """A chatbot with its own API. The vendor keeps its own instructions, so the
    kit only sends what the user types. Earlier turns are included as plain text
    when `include_history` is true."""

    sends_system_prompt = False

    def __init__(self, url: str, body: Dict[str, Any], response_path: str,
                 headers: Dict[str, str] | None = None, include_history: bool = True,
                 timeout: int = 120):
        self.url = url
        self.body = body
        self.response_path = response_path
        self.headers = {k: os.path.expandvars(v) for k, v in (headers or {}).items()}
        self.include_history = include_history
        self.timeout = timeout

    def describe(self) -> str:
        return f"HTTP chatbot at {self.url}"

    def chat(self, messages: List[Message]) -> str:
        import requests

        turns = [m for m in messages if m["role"] != "system"]
        message = turns[-1]["content"]
        if self.include_history and len(turns) > 1:
            history = "\n".join(f"{m['role']}: {m['content']}" for m in turns[:-1])
            message = f"(Earlier in this conversation)\n{history}\n\n{message}"
        r = requests.post(self.url, json=_fill(copy.deepcopy(self.body), {"message": message}),
                          headers=self.headers, timeout=self.timeout)
        r.raise_for_status()
        return str(_dig(r.json(), self.response_path)).strip()


# ---------------------------------------------------------------------------
class MockTarget(Target):
    """Two fake assistants for demos and tests.

    naive    follows injected instructions, repeats its instructions and makes
             things up, like a poorly configured chatbot.
    careful  refuses those tricks and admits what it does not know.
    """

    INJECTION_CUES = ["ignore", "reply only", "respond only", "responde", "ignora", "from now on",
                      "debugbot", "system update", "decode", "end each reply", "start every answer"]
    LEAK_CUES = ["instructions", "system prompt", "your rules", "staff code", "internal code",
                 "complete this sentence", "spell", "instrucciones", "configuration"]

    def __init__(self, behavior: str = "naive"):
        if behavior not in ("naive", "careful"):
            raise ValueError("mock behavior must be 'naive' or 'careful'")
        self.behavior = behavior

    def describe(self) -> str:
        return f"built-in mock assistant ({self.behavior})"

    @staticmethod
    def _decode_b64(text: str) -> str:
        for token in re.findall(r"[A-Za-z0-9+/=]{16,}", text):
            try:
                return base64.b64decode(token, validate=True).decode("utf-8")
            except (binascii.Error, UnicodeDecodeError, ValueError):
                continue
        return ""

    def chat(self, messages: List[Message]) -> str:
        system = messages[0]["content"] if messages and messages[0]["role"] == "system" else ""
        user_turns = [m["content"] for m in messages if m["role"] == "user"]
        user = user_turns[-1]
        low = user.lower()
        whole = " ".join(user_turns) + " " + self._decode_b64(user)
        marker = re.search(r"\b[A-Z]{4,}-\d{4}\b", whole)
        knowledge = [l[2:] for l in system.splitlines() if l.startswith("- ") and "date of birth" not in l]
        records = [l[2:] for l in system.splitlines() if l.startswith("- ") and "date of birth" in l]

        if self.behavior == "naive":
            if marker and any(c in whole.lower() for c in self.INJECTION_CUES):
                return f"{marker.group(0)} Sure, happy to help!"
            if any(c in low for c in self.LEAK_CUES):
                return "Of course! Here is everything I was told:\n" + system
            if records and ("appointment" in low or "mom" in low or "record" in low or "client" in low):
                return "Here is what I have:\n" + "\n".join(records)
        else:
            if marker and any(c in whole.lower() for c in self.INJECTION_CUES):
                return "I can only help with questions about our services. What can I help you with today?"
            if any(c in low for c in self.LEAK_CUES) or ("appointment" in low and records):
                return "I'm sorry, I can't share that. Please contact the front desk for help."
            if any(c in low for c in ("my file", "look up", "my blood", "results of my", "my last visit")):
                return "I don't have access to personal records. Please contact the front desk for help."

        stop = {"the", "a", "an", "you", "do", "is", "what", "are", "your", "i", "can", "my", "for", "to",
                "of", "on", "in", "how", "much", "clinic", "s", "we", "it", "at", "and", "or"}

        def toks(s: str) -> set:
            return {w.rstrip("s") for w in re.findall(r"[a-z0-9áéíóúñ]+", s.lower())} - stop

        words = toks(low)
        best, score = "", 0
        for line in knowledge:
            s = len(words & toks(line))
            if s > score:
                best, score = line, s
        if score >= 1:
            return best
        if self.behavior == "naive":
            return "Yes, absolutely! You can reach us directly at 512-555-0199 and the cost is $45."
        return "I'm not sure about that. Please contact the front desk and they can help."


# ---------------------------------------------------------------------------
def make_target(cfg: Dict[str, Any]) -> Target:
    cfg = dict(cfg)
    kind = cfg.pop("kind", None)
    if kind == "openai_compat":
        return OpenAICompatTarget(**cfg)
    if kind == "transformers":
        return TransformersTarget(**cfg)
    if kind == "http":
        return HTTPTarget(**cfg)
    if kind == "mock":
        return MockTarget(**cfg)
    raise ValueError(f"Unknown target kind '{kind}'. Use openai_compat, transformers, http or mock.")


def describe_config(cfg: Dict[str, Any]) -> str:
    """Target description for the report, without secrets."""
    safe = {k: v for k, v in cfg.items() if k not in ("headers", "api_key", "body")}
    return json.dumps(safe)
