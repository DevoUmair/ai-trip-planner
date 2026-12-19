"""Thin LLM interface so the graph is provider-agnostic and trivially stub-able in tests."""
from __future__ import annotations

import json
import re
from typing import Protocol, TypeVar

from pydantic import BaseModel

from config.settings import Settings

T = TypeVar("T", bound=BaseModel)


class LLM(Protocol):
    def structured(self, schema: type[T], system: str, user: str) -> T: ...


class LLMUnavailable(RuntimeError):
    pass


def parse_json_reply(schema: type[T], text: str) -> T:
    """Validate the outermost {...} in a model reply (tolerates <think> blocks and code fences)."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    return schema.model_validate_json(text[text.index("{"):text.rindex("}") + 1])


class LangChainLLM:
    def __init__(self, settings: Settings, model_name: str | None = None, temperature: float = 0.2):
        if settings.llm_provider == "anthropic":
            if not settings.anthropic_api_key:
                raise LLMUnavailable("ANTHROPIC_API_KEY is not set.")
            from langchain_anthropic import ChatAnthropic
            self.model = ChatAnthropic(model=model_name or settings.anthropic_model, temperature=temperature,
                                       api_key=settings.anthropic_api_key, timeout=60, max_retries=2)
        else:
            if not settings.groq_api_key:
                raise LLMUnavailable("GROQ_API_KEY is not set.")
            from langchain_groq import ChatGroq
            self.model = ChatGroq(model=model_name or settings.groq_model, temperature=temperature,
                                  api_key=settings.groq_api_key, timeout=60, max_retries=5)          # waits out per-minute token limits (429 retry-after)

    def structured(self, schema: type[T], system: str, user: str) -> T:
        from langchain_core.messages import HumanMessage, SystemMessage
        runnable = self.model.with_structured_output(schema)
        last: Exception | None = None
        for _ in range(2):  # models occasionally emit malformed tool-call JSON; one retry fixes most
            try:
                out = runnable.invoke([SystemMessage(content=system), HumanMessage(content=user)])
                return out if isinstance(out, schema) else schema.model_validate(out)
            except Exception as e:  # noqa: BLE001
                last = e
        try:  # some models botch the tool call itself (e.g. misspell the tool name): ask for plain JSON instead
            ask = (f"{system}\nReply with ONLY one JSON object (no prose, no code fence) matching this JSON schema:\n"
                   f"{json.dumps(schema.model_json_schema())}")
            text = str(self.model.invoke([SystemMessage(content=ask), HumanMessage(content=user)]).content)
            return parse_json_reply(schema, text)
        except Exception:  # noqa: BLE001
            raise last


def get_llm(settings: Settings, judge: bool = False) -> LLM:
    # The judge may run on a different model so it isn't grading its own homework.
    return LangChainLLM(settings, model_name=(settings.judge_model if judge else None),
                        temperature=0.0 if judge else 0.2)
