"""Entidades do domínio. Não dependem de FastAPI, banco nem provedor de IA."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator

GOAL_MIN, GOAL_MAX = 10, 500
HOURS_MIN, HOURS_MAX = 1, 60
DEADLINE_MIN_DAYS, DEADLINE_MAX_DAYS = 7, 52 * 7
SYLLABUS_MAX = 20_000


class PlanRequest(BaseModel):
    """Entrada do POST /plans. Validada antes de qualquer chamada ao LLM."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    goal: str
    deadline: date
    hours_per_week: float
    syllabus: str | None = None

    @field_validator("goal")
    @classmethod
    def _goal(cls, v: str) -> str:
        if not GOAL_MIN <= len(v) <= GOAL_MAX:
            raise ValueError(f"goal deve ter entre {GOAL_MIN} e {GOAL_MAX} caracteres")
        return v

    @field_validator("deadline")
    @classmethod
    def _deadline(cls, v: date) -> date:
        days = (v - date.today()).days
        if not DEADLINE_MIN_DAYS <= days <= DEADLINE_MAX_DAYS:
            raise ValueError("deadline deve estar entre 7 dias e 52 semanas a partir de hoje")
        return v

    @field_validator("hours_per_week")
    @classmethod
    def _hours(cls, v: float) -> float:
        if not HOURS_MIN <= v <= HOURS_MAX:
            raise ValueError(f"hours_per_week deve estar entre {HOURS_MIN} e {HOURS_MAX}")
        return v

    @field_validator("syllabus")
    @classmethod
    def _syllabus(cls, v: str | None) -> str | None:
        if v is not None and len(v) > SYLLABUS_MAX:
            raise ValueError("syllabus excede 20.000 caracteres")
        return v or None


# --- Saída do LLM ------------------------------------------------------------
# Schema estrito: sem defaults, sem campos extras. O JSON Schema enviado ao
# provedor sai daqui (LLMPlan.model_json_schema()), então é a fonte única.


class LLMTask(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str
    description: str
    hours: float


class LLMWeek(BaseModel):
    model_config = ConfigDict(extra="forbid")
    week_number: int
    focus: str
    tasks: list[LLMTask]


class LLMPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str
    summary: str
    weeks: list[LLMWeek]


# --- Plano final (o que a API devolve e o banco guarda) ----------------------


class Task(BaseModel):
    title: str
    description: str
    hours: float


class Week(BaseModel):
    week_number: int
    start_date: date
    end_date: date
    focus: str
    total_hours: float
    tasks: list[Task]


class StudyPlan(BaseModel):
    id: str
    title: str
    summary: str
    goal: str
    deadline: date
    hours_per_week: float
    total_hours: float
    weeks: list[Week]
    warnings: list[str]
    created_at: datetime


# --- Registro de cada chamada ao LLM -----------------------------------------

AttemptOutcome = Literal[
    "ok",
    "schema_error",
    "business_error",
    "truncated",
    "refused",
    "timeout",
    "rate_limited",
    "quota_exhausted",
    "provider_error",
    "config_error",
    "bad_request",
]


class GenerationAttempt(BaseModel):
    request_id: str
    attempt: int
    provider: str
    model: str
    prompt_version: str
    temperature: float
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    latency_ms: int
    finish_reason: str | None = None
    outcome: AttemptOutcome
    error_code: str | None = None
    error_detail: str | None = None
    raw_output: str | None = None
    created_at: datetime
