"""Regras de negócio do plano.

Regra geral: o que o servidor consegue calcular sozinho (datas, numeração,
totais) ele calcula e sobrescreve, sem gastar retry. O LLM só é cobrado pelo
que exige julgamento: distribuir conteúdo e horas.
"""

import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from app.domain.models import LLMPlan, StudyPlan, Task, Week

WEEK_HOURS_TOLERANCE = 0.10  # semana pode passar até 10% de hours_per_week
TOTAL_HOURS_TOLERANCE = 0.05  # plano pode passar até 5% de total_hours
UNDERUSED_RATIO = 0.5  # abaixo de 50% de total_hours vira aviso
TASK_MIN_HOURS = 0.25
TASKS_PER_WEEK = (1, 10)


@dataclass(frozen=True)
class PlanBudget:
    """Derivados calculados no servidor; vão no prompt e embasam as checagens."""

    today: date
    deadline: date
    hours_per_week: float

    @property
    def weeks_available(self) -> int:
        return math.ceil((self.deadline - self.today).days / 7)

    @property
    def total_hours(self) -> float:
        return self.weeks_available * self.hours_per_week


def _fmt(h: float) -> str:
    return f"{h:g}h"


def hard_violations(plan: LLMPlan, budget: PlanBudget) -> list[str]:
    """Violações que exigem nova tentativa do LLM."""
    errors: list[str] = []
    hpw = budget.hours_per_week

    if len(plan.weeks) != budget.weeks_available:
        errors.append(
            f"o plano tem {len(plan.weeks)} semanas, mas deve ter exatamente "
            f"{budget.weeks_available}"
        )

    week_max = hpw * (1 + WEEK_HOURS_TOLERANCE)
    for i, week in enumerate(plan.weeks, start=1):
        n = len(week.tasks)
        if not TASKS_PER_WEEK[0] <= n <= TASKS_PER_WEEK[1]:
            errors.append(f"semana {i} tem {n} tarefas (deve ter de 1 a 10)")
        week_hours = sum(t.hours for t in week.tasks)
        if week_hours > week_max:
            errors.append(f"semana {i} tem {_fmt(week_hours)} (máximo {_fmt(hpw)})")
        for t in week.tasks:
            if not TASK_MIN_HOURS <= t.hours <= hpw:
                errors.append(
                    f"tarefa '{t.title}' da semana {i} tem {_fmt(t.hours)} "
                    f"(deve ficar entre {_fmt(TASK_MIN_HOURS)} e {_fmt(hpw)})"
                )

    total = sum(t.hours for w in plan.weeks for t in w.tasks)
    if total > budget.total_hours * (1 + TOTAL_HOURS_TOLERANCE):
        errors.append(f"total de {_fmt(total)} (máximo {_fmt(budget.total_hours)})")
    return errors


def finalize(
    plan: LLMPlan, budget: PlanBudget, *, plan_id: str, goal: str, now: datetime
) -> StudyPlan:
    """Aplica as correções leves (renumera, recalcula datas e totais) e gera avisos."""
    warnings: list[str] = []
    if [w.week_number for w in plan.weeks] != list(range(1, len(plan.weeks) + 1)):
        warnings.append("week_numbers_fixed")

    weeks: list[Week] = []
    for i, w in enumerate(plan.weeks, start=1):
        start = budget.today + timedelta(days=7 * (i - 1))
        end = min(start + timedelta(days=6), budget.deadline)
        tasks = [Task(title=t.title, description=t.description, hours=t.hours) for t in w.tasks]
        weeks.append(
            Week(
                week_number=i,
                start_date=start,
                end_date=end,
                focus=w.focus,
                total_hours=round(sum(t.hours for t in tasks), 2),
                tasks=tasks,
            )
        )

    total = round(sum(w.total_hours for w in weeks), 2)
    if total < budget.total_hours * UNDERUSED_RATIO:
        warnings.append("underused_hours")

    return StudyPlan(
        id=plan_id,
        title=plan.title,
        summary=plan.summary,
        goal=goal,
        deadline=budget.deadline,
        hours_per_week=budget.hours_per_week,
        total_hours=total,
        weeks=weeks,
        warnings=warnings,
        created_at=now,
    )
