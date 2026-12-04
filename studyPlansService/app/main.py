"""Composição: o único lugar que escolhe as implementações concretas."""

from fastapi import FastAPI

from app.adapters.api import build_router, install_middleware_and_handlers
from app.adapters.fake_generator import FakeGenerator
from app.adapters.openai_generator import OpenAICompatibleGenerator
from app.adapters.sqlite_repository import SqlitePlanRepository
from app.application.create_plan import CreatePlan
from app.config import Settings
from app.logging_config import configure_logging
from app.ports import PlanGenerator, PlanRepository


def build_generator(settings: Settings) -> PlanGenerator:
    if settings.llm_provider == "fake":
        return FakeGenerator()
    return OpenAICompatibleGenerator(
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key.get_secret_value(),
        model=settings.llm_model,
        temperature=settings.llm_temperature,
    )


def create_app(
    settings: Settings | None = None,
    generator: PlanGenerator | None = None,
    repository: PlanRepository | None = None,
) -> FastAPI:
    settings = settings or Settings()
    configure_logging(settings.log_level)
    generator = generator or build_generator(settings)
    repository = repository or SqlitePlanRepository(settings.database_url)
    create_plan = CreatePlan(
        generator,
        repository,
        max_retries=settings.llm_max_retries,
        llm_timeout_s=settings.llm_timeout_s,
        request_budget_s=settings.request_budget_s,
    )
    app = FastAPI(title="Road2Learn - Study Plans Service", version="0.1.0")
    install_middleware_and_handlers(app)
    app.include_router(build_router(create_plan, repository))
    return app


app = create_app()
