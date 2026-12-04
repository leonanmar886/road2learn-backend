"""LLM falso: usado nos testes e para rodar a API sem chave (LLM_PROVIDER=fake)."""

import json
import re
from collections.abc import Callable, Iterable
from typing import Any

from app.domain.errors import GenerationError
from app.ports import LLMResponse

Scripted = str | LLMResponse | GenerationError


def sample_plan_json(weeks: int, hours_per_week: float) -> str:
    """Plano válido e determinístico: duas tarefas por semana, usando todas as horas."""
    half = round(hours_per_week / 2, 2)
    return json.dumps(
        {
            "title": "Plano de estudos",
            "summary": "Plano gerado pelo FakeGenerator.",
            "weeks": [
                {
                    "week_number": i,
                    "focus": f"Tema da semana {i}",
                    "tasks": [
                        {"title": f"Teoria {i}", "description": "Ler e resumir.", "hours": half},
                        {"title": f"Prática {i}", "description": "Exercícios.",
                         "hours": round(hours_per_week - half, 2)},
                    ],
                }
                for i in range(1, weeks + 1)
            ],
        },
        ensure_ascii=False,
    )


def _from_prompt(messages: list[dict[str, str]]) -> str:
    user = next(m["content"] for m in messages if m["role"] == "user")
    weeks = int(re.search(r"weeks_available: (\d+)", user).group(1))  # type: ignore[union-attr]
    hours = float(re.search(r"hours_per_week: ([\d.]+)", user).group(1))  # type: ignore[union-attr]
    return sample_plan_json(weeks, hours)


class FakeGenerator:
    """Sem roteiro: responde um plano válido lendo o prompt.
    Com roteiro: devolve (ou levanta) cada item da lista, em ordem."""

    provider = "fake"
    model = "fake-model"
    temperature = 0.0

    def __init__(self, script: Iterable[Scripted] | None = None,
                 default: Callable[[list[dict[str, str]]], str] = _from_prompt):
        self.script = list(script) if script is not None else None
        self.default = default
        self.calls: list[dict[str, Any]] = []

    def generate(self, messages: list[dict[str, str]], json_schema: dict[str, Any], *,
                 max_tokens: int, timeout_s: float) -> LLMResponse:
        self.calls.append({"messages": messages, "max_tokens": max_tokens, "timeout_s": timeout_s})
        if self.script is None:
            item: Scripted = self.default(messages)
        else:
            item = self.script.pop(0)
        if isinstance(item, GenerationError):
            raise item
        if isinstance(item, LLMResponse):
            return item
        return LLMResponse(content=item, finish_reason="stop", prompt_tokens=100, completion_tokens=200)
