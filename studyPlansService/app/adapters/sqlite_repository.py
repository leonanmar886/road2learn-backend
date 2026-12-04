"""Persistência com SQLModel. Tabelas: plans (só sucesso) e generation_attempts
(uma linha por chamada ao LLM, inclusive as que falharam)."""

from datetime import datetime
from pathlib import Path

from sqlalchemy import JSON, Column
from sqlalchemy.pool import StaticPool
from sqlmodel import Field, Session, SQLModel, create_engine

from app.domain.models import GenerationAttempt, PlanRequest, StudyPlan


class PlanRow(SQLModel, table=True):
    __tablename__ = "plans"

    id: str = Field(primary_key=True)
    request_id: str = Field(index=True)
    request: dict = Field(sa_column=Column(JSON))  # entrada original
    plan: dict = Field(sa_column=Column(JSON))  # plano final
    warnings: list = Field(sa_column=Column(JSON))
    attempts_used: int
    model: str
    prompt_version: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    latency_ms: int
    created_at: datetime


class GenerationAttemptRow(SQLModel, table=True):
    __tablename__ = "generation_attempts"

    id: int | None = Field(default=None, primary_key=True)
    request_id: str = Field(index=True)
    attempt: int
    provider: str
    model: str
    prompt_version: str
    temperature: float
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    latency_ms: int
    finish_reason: str | None = None
    outcome: str
    error_code: str | None = None
    error_detail: str | None = None
    raw_output: str | None = None
    created_at: datetime


def _sum(values: list[int | None]) -> int | None:
    known = [v for v in values if v is not None]
    return sum(known) if known else None


class SqlitePlanRepository:
    def __init__(self, database_url: str):
        if database_url.startswith("sqlite:///") and ":memory:" not in database_url:
            Path(database_url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
        connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
        # :memory: precisa de uma conexão só, senão cada sessão vê um banco vazio
        pool = {"poolclass": StaticPool} if ":memory:" in database_url else {}
        self.engine = create_engine(database_url, connect_args=connect_args, **pool)
        SQLModel.metadata.create_all(self.engine)

    def save_attempt(self, attempt: GenerationAttempt) -> None:
        with Session(self.engine) as s:
            s.add(GenerationAttemptRow(**attempt.model_dump()))
            s.commit()

    def save_plan(self, plan: StudyPlan, *, request_id: str, request: PlanRequest,
                  attempts: list[GenerationAttempt]) -> None:
        last = attempts[-1]
        row = PlanRow(
            id=plan.id,
            request_id=request_id,
            request=request.model_dump(mode="json"),
            plan=plan.model_dump(mode="json"),
            warnings=plan.warnings,
            attempts_used=len(attempts),
            model=last.model,
            prompt_version=last.prompt_version,
            prompt_tokens=_sum([a.prompt_tokens for a in attempts]),
            completion_tokens=_sum([a.completion_tokens for a in attempts]),
            latency_ms=sum(a.latency_ms for a in attempts),
            created_at=plan.created_at,
        )
        with Session(self.engine) as s:
            s.add(row)
            s.commit()

    def get_plan(self, plan_id: str) -> StudyPlan | None:
        with Session(self.engine) as s:
            row = s.get(PlanRow, plan_id)
            return StudyPlan.model_validate(row.plan) if row else None
