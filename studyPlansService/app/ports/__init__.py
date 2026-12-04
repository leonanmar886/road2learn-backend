"""Portas: os dois únicos pontos de troca da aplicação.

- PlanGenerator: qualquer provedor de LLM (Groq, OpenRouter, fake nos testes).
- PlanRepository: onde planos e tentativas ficam salvos (SQLite no MVP).
"""

from dataclasses import dataclass
from typing import Any, Protocol

from app.domain.models import GenerationAttempt, PlanRequest, StudyPlan


@dataclass
class LLMResponse:
    content: str | None
    finish_reason: str | None
    refusal: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


class PlanGenerator(Protocol):
    provider: str
    model: str
    temperature: float

    def generate(
        self,
        messages: list[dict[str, str]],
        json_schema: dict[str, Any],
        *,
        max_tokens: int,
        timeout_s: float,
    ) -> LLMResponse:
        """Faz UMA chamada ao LLM. Não faz retry (quem decide é o caso de uso).

        Erros do provedor devem sair como subclasses de GenerationError.
        """
        ...


class PlanRepository(Protocol):
    def save_attempt(self, attempt: GenerationAttempt) -> None: ...

    def save_plan(
        self,
        plan: StudyPlan,
        *,
        request_id: str,
        request: PlanRequest,
        attempts: list[GenerationAttempt],
    ) -> None: ...

    def get_plan(self, plan_id: str) -> StudyPlan | None: ...
