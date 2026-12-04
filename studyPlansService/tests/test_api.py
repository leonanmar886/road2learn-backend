from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.adapters.fake_generator import FakeGenerator
from app.adapters.sqlite_repository import SqlitePlanRepository
from app.config import Settings
from app.domain import errors
from app.main import create_app


def client(script=None) -> TestClient:
    settings = Settings(database_url="sqlite:///:memory:", llm_provider="fake")
    app = create_app(settings, FakeGenerator(script), SqlitePlanRepository(settings.database_url))
    return TestClient(app)


def body(**kw):
    data = {"goal": "Aprender o básico de FastAPI",
            "deadline": (date.today() + timedelta(days=28)).isoformat(), "hours_per_week": 10}
    return data | kw


def test_post_e_get():
    c = client()
    r = c.post("/plans", json=body())
    assert r.status_code == 201, r.text
    plan = r.json()
    assert len(plan["weeks"]) == 4 and r.headers["X-Request-ID"]
    assert c.get(f"/plans/{plan['id']}").json() == plan


def test_get_inexistente():
    r = client().get("/plans/nao-existe")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "plan_not_found"


def test_validacao_de_entrada_sem_chamar_llm():
    gen_script: list = []  # se chamar o LLM, pop() de lista vazia explode
    c = client(gen_script)
    cases = [
        body(goal="curto"),
        body(hours_per_week=0),
        body(deadline=(date.today() + timedelta(days=3)).isoformat()),
        body(syllabus="x" * 20_001),
        body(extra="nao pode"),
    ]
    for b in cases:
        assert c.post("/plans", json=b).status_code == 422, b


def test_erros_do_llm_viram_formato_padrao():
    r = client([errors.LLMRateLimited("429 bruto do provedor", retry_after=30)]).post("/plans", json=body())
    assert r.status_code == 503 and r.headers["Retry-After"] == "30"
    err = r.json()["error"]
    assert err["code"] == "llm_rate_limited" and err["request_id"] == r.headers["X-Request-ID"]
    assert "bruto" not in r.text  # detalhe do provedor não vaza


def test_saida_invalida_502():
    r = client(["x", "y", "z"]).post("/plans", json=body())
    assert r.status_code == 502 and r.json()["error"]["code"] == "llm_invalid_output"


def test_config_error_500():
    r = client([errors.LLMConfigError("401 invalid key")]).post("/plans", json=body())
    assert r.status_code == 500 and "401" not in r.text
