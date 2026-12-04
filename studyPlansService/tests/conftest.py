import os

# Antes de importar o app: nunca chamar IA de verdade nem criar arquivo de banco.
os.environ["LLM_PROVIDER"] = "fake"
os.environ["DATABASE_URL"] = "sqlite:///:memory:"

from datetime import date, timedelta  # noqa: E402

import pytest  # noqa: E402

from app.adapters.sqlite_repository import SqlitePlanRepository  # noqa: E402
from app.domain.models import PlanRequest  # noqa: E402


@pytest.fixture
def repo() -> SqlitePlanRepository:
    return SqlitePlanRepository("sqlite:///:memory:")


@pytest.fixture
def plan_request() -> PlanRequest:
    # 28 dias -> 4 semanas; 10 h/semana -> 40 h no total
    return PlanRequest(
        goal="Aprender o básico de FastAPI",
        deadline=date.today() + timedelta(days=28),
        hours_per_week=10,
    )
