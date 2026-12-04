"""Rotas FastAPI. Traduz HTTP <-> caso de uso; não tem regra de negócio."""

import logging
import uuid

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.application.create_plan import CreatePlan
from app.domain.errors import GenerationError
from app.domain.models import PlanRequest, StudyPlan
from app.logging_config import request_id_var
from app.ports import PlanRepository

log = logging.getLogger(__name__)


def error_body(code: str, message: str) -> dict:
    return {"error": {"code": code, "message": message, "request_id": request_id_var.get()}}


def build_router(create_plan: CreatePlan, repository: PlanRepository) -> APIRouter:
    router = APIRouter()

    @router.post("/plans", status_code=201, response_model=StudyPlan)
    async def post_plan(body: PlanRequest) -> StudyPlan:
        # O SDK é síncrono: roda numa thread para não travar o event loop.
        return await run_in_threadpool(create_plan.execute, body, request_id_var.get() or "")

    @router.get("/plans/{plan_id}", response_model=StudyPlan)
    def get_plan(plan_id: str):
        plan = repository.get_plan(plan_id)
        if plan is None:
            return JSONResponse(error_body("plan_not_found", "Plano não encontrado."), status_code=404)
        return plan

    @router.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    return router


def install_middleware_and_handlers(app: FastAPI) -> None:
    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        rid = str(uuid.uuid4())
        token = request_id_var.set(rid)
        try:
            response = await call_next(request)
        finally:
            request_id_var.reset(token)
        response.headers["X-Request-ID"] = rid
        return response

    @app.exception_handler(GenerationError)
    async def generation_error_handler(request: Request, exc: GenerationError):
        # O detalhe cru (mensagem do provedor) só vai para o log, nunca na resposta.
        log.error("generation_failed", extra={"error_code": exc.code, "detail": exc.detail[:2000]})
        headers = {}
        if exc.code == "llm_rate_limited" and exc.retry_after is not None:
            headers["Retry-After"] = str(int(exc.retry_after + 0.999))
        return JSONResponse(error_body(exc.code, exc.message), status_code=exc.status, headers=headers)
