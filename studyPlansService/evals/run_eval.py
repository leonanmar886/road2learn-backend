"""Roda os casos de evals/cases.jsonl contra o LLM configurado no .env, em série.

    uv run python -m evals.run_eval --pause 30

Cada chamada fica salva em generation_attempts (DATABASE_URL), então dá para
comparar modelos e prompts depois com SQL. O free tier do Groq aceita ~8K
tokens/min: mantenha a pausa entre casos.
"""

import argparse
import json
import time
import uuid
from datetime import date, timedelta
from pathlib import Path

from app.adapters.sqlite_repository import SqlitePlanRepository
from app.application.create_plan import CreatePlan
from app.config import Settings
from app.domain.errors import GenerationError
from app.domain.models import PlanRequest
from app.logging_config import configure_logging
from app.main import build_generator

CASES = Path(__file__).with_name("cases.jsonl")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pause", type=float, default=30, help="segundos entre casos")
    parser.add_argument("--only", help="roda só o caso com este id")
    args = parser.parse_args()

    settings = Settings()
    configure_logging("WARNING")
    generator = build_generator(settings)
    use_case = CreatePlan(
        generator,
        SqlitePlanRepository(settings.database_url),
        max_retries=settings.llm_max_retries,
        llm_timeout_s=settings.llm_timeout_s,
        request_budget_s=settings.request_budget_s,
    )

    cases = [json.loads(line) for line in CASES.read_text(encoding="utf-8").splitlines() if line.strip()]
    if args.only:
        cases = [c for c in cases if c["id"] == args.only]

    results = []
    for i, case in enumerate(cases):
        if i:
            time.sleep(args.pause)
        request = PlanRequest(
            goal=case["goal"],
            deadline=date.today() + timedelta(days=case["deadline_days"]),
            hours_per_week=case["hours_per_week"],
            syllabus=case.get("syllabus"),
        )
        rid = f"eval-{case['id']}-{uuid.uuid4().hex[:8]}"
        started = time.monotonic()
        try:
            plan = use_case.execute(request, rid)
            row = {"id": case["id"], "ok": True, "warnings": plan.warnings,
                   "weeks": len(plan.weeks), "total_hours": plan.total_hours}
        except GenerationError as e:
            row = {"id": case["id"], "ok": False, "error": e.code}
        row["request_id"] = rid
        row["seconds"] = round(time.monotonic() - started, 1)
        results.append(row)
        print(json.dumps(row, ensure_ascii=False))

    ok = sum(r["ok"] for r in results)
    print(f"\n{ok}/{len(results)} planos válidos com {generator.model}")
    print("Tentativas por caso: SELECT request_id, attempt, outcome, error_detail "
          "FROM generation_attempts WHERE request_id LIKE 'eval-%';")


if __name__ == "__main__":
    main()
