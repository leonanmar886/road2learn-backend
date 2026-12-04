"""Caso de uso CreatePlan: orquestra validação, chamadas ao LLM, retries e
persistência. Contador único: no máximo 1 + LLM_MAX_RETRIES chamadas por
requisição, somando falhas de schema, de negócio e erros transitórios."""

import logging
import random
import time
import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any

from pydantic import ValidationError

from app.application import prompts
from app.domain.errors import (
    OUTCOME_BY_ERROR,
    GenerationError,
    LLMInvalidOutput,
    LLMRateLimited,
    LLMRefused,
)
from app.domain.models import AttemptOutcome, GenerationAttempt, LLMPlan, PlanRequest, StudyPlan
from app.domain.rules import PlanBudget, finalize, hard_violations
from app.ports import PlanGenerator, PlanRepository

log = logging.getLogger(__name__)

MAX_FEEDBACK_ERRORS = 10
MAX_ECHO_CHARS = 12_000  # resposta inválida maior que isso não volta ao modelo
MAX_RATE_LIMIT_WAIT_S = 10
DETAIL_MAX = 2_000


def _strict_schema(model: type[LLMPlan]) -> dict[str, Any]:
    """JSON Schema do Pydantic com os $defs embutidos (mais compatível entre provedores)."""
    schema = model.model_json_schema()
    defs = schema.pop("$defs", {})

    def inline(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                return inline(defs[node["$ref"].split("/")[-1]])
            return {k: inline(v) for k, v in node.items()}
        if isinstance(node, list):
            return [inline(v) for v in node]
        return node

    return inline(schema)


PLAN_SCHEMA = _strict_schema(LLMPlan)


def _summarize(err: ValidationError) -> list[str]:
    out = []
    for e in err.errors()[:MAX_FEEDBACK_ERRORS]:
        loc = ".".join(str(p) for p in e["loc"]) or "(raiz)"
        out.append(f"{loc}: {e['msg']}")
    return out


class CreatePlan:
    def __init__(
        self,
        generator: PlanGenerator,
        repository: PlanRepository,
        *,
        max_retries: int = 2,
        llm_timeout_s: float = 60,
        request_budget_s: float = 90,
        max_tokens: int = 8192,
        today: Callable[[], date] = date.today,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.generator = generator
        self.repository = repository
        self.max_calls = 1 + max_retries
        self.llm_timeout_s = llm_timeout_s
        self.request_budget_s = request_budget_s
        self.max_tokens = max_tokens
        self.today = today
        self.clock = clock
        self.sleep = sleep

    def execute(self, request: PlanRequest, request_id: str) -> StudyPlan:
        budget = PlanBudget(self.today(), request.deadline, request.hours_per_week)
        base_messages = prompts.build_messages(request, budget)
        messages = base_messages
        max_tokens = self.max_tokens
        ends_at = self.clock() + self.request_budget_s
        attempts: list[GenerationAttempt] = []
        last_error: GenerationError = LLMInvalidOutput("nenhuma tentativa executada")

        log.info(
            "plan_requested",
            extra={
                "weeks_available": budget.weeks_available,
                "hours_per_week": request.hours_per_week,
                "syllabus_chars": len(request.syllabus or ""),
            },
        )

        def record(n: int, started: float, outcome: AttemptOutcome, **kw: Any) -> None:
            attempt = GenerationAttempt(
                request_id=request_id,
                attempt=n,
                provider=self.generator.provider,
                model=self.generator.model,
                prompt_version=prompts.PROMPT_VERSION,
                temperature=self.generator.temperature,
                latency_ms=int((self.clock() - started) * 1000),
                outcome=outcome,
                created_at=datetime.now(UTC),
                **kw,
            )
            if attempt.error_detail:
                attempt.error_detail = attempt.error_detail[:DETAIL_MAX]
            attempts.append(attempt)
            self.repository.save_attempt(attempt)
            level = logging.INFO if outcome == "ok" else logging.WARNING
            log.log(
                level,
                "llm_call",
                extra={
                    "attempt": n,
                    "outcome": outcome,
                    "model": attempt.model,
                    "latency_ms": attempt.latency_ms,
                    "prompt_tokens": attempt.prompt_tokens,
                    "completion_tokens": attempt.completion_tokens,
                    "error_code": attempt.error_code,
                },
            )

        def retry_with(content: str, feedback: str) -> list[dict[str, str]]:
            echo = [{"role": "assistant", "content": content}] if len(content) <= MAX_ECHO_CHARS else []
            return [*base_messages, *echo, {"role": "user", "content": feedback}]

        for n in range(1, self.max_calls + 1):
            remaining = ends_at - self.clock()
            if remaining <= 1:
                break
            started = self.clock()
            try:
                resp = self.generator.generate(
                    messages,
                    PLAN_SCHEMA,
                    max_tokens=max_tokens,
                    timeout_s=min(self.llm_timeout_s, remaining),
                )
            except GenerationError as e:
                record(
                    n, started, OUTCOME_BY_ERROR.get(type(e), "provider_error"),
                    error_code=e.code, error_detail=e.detail,
                )
                last_error = e
                if not e.transient:
                    raise
                wait = 2 ** (n - 1) + random.uniform(0, 0.5)
                if isinstance(e, LLMRateLimited) and e.retry_after is not None:
                    if e.retry_after > MAX_RATE_LIMIT_WAIT_S:
                        raise
                    wait = e.retry_after
                if n == self.max_calls or self.clock() + wait >= ends_at:
                    raise
                self.sleep(wait)
                continue

            usage = {"prompt_tokens": resp.prompt_tokens, "completion_tokens": resp.completion_tokens,
                     "finish_reason": resp.finish_reason}

            if resp.refusal:
                record(n, started, "refused", error_code="llm_refused", error_detail=resp.refusal, **usage)
                raise LLMRefused(resp.refusal)

            content = resp.content or ""
            if not content.strip() or resp.finish_reason == "length":
                record(n, started, "truncated", error_code="llm_invalid_output",
                       error_detail="resposta vazia ou cortada", raw_output=content or None, **usage)
                last_error = LLMInvalidOutput("resposta vazia ou cortada")
                max_tokens *= 2
                messages = [*base_messages, {"role": "user", "content": prompts.TRUNCATED_FEEDBACK}]
                continue

            try:
                draft = LLMPlan.model_validate_json(content)
            except ValidationError as err:
                errors = _summarize(err)
                record(n, started, "schema_error", error_code="llm_invalid_output",
                       error_detail="\n".join(errors), raw_output=content, **usage)
                last_error = LLMInvalidOutput("; ".join(errors))
                messages = retry_with(content, prompts.schema_feedback(errors))
                continue

            violations = hard_violations(draft, budget)
            if violations:
                record(n, started, "business_error", error_code="llm_invalid_output",
                       error_detail="\n".join(violations), raw_output=content, **usage)
                last_error = LLMInvalidOutput("; ".join(violations))
                messages = retry_with(content, prompts.business_feedback(violations[:MAX_FEEDBACK_ERRORS]))
                continue

            record(n, started, "ok", **usage)
            plan = finalize(draft, budget, plan_id=str(uuid.uuid4()), goal=request.goal,
                            now=datetime.now(UTC))
            self.repository.save_plan(plan, request_id=request_id, request=request, attempts=attempts)
            log.info("plan_created", extra={"plan_id": plan.id, "attempts_used": n,
                                            "warnings": plan.warnings})
            return plan

        # orçamento ou tentativas esgotados: devolve o último motivo
        raise last_error
