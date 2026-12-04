# Study Plans Service

Gera planos de estudo semanais com IA generativa a partir de um objetivo,
um prazo, horas por semana e, opcionalmente, o texto de uma ementa.

## Rodar localmente

Precisa de [uv](https://docs.astral.sh/uv/) e Python 3.12+.

```bash
cd studyPlansService
cp .env.example .env          # preencha LLM_API_KEY (chave do console Groq)
uv sync
uv run uvicorn app.main:app --reload --port 8002
```

Sem chave? Use `LLM_PROVIDER=fake` no `.env`: a API responde um plano fixo,
sem chamar IA. Documentação interativa em http://localhost:8002/docs.

```bash
curl -X POST localhost:8002/plans -H "content-type: application/json" \
  -d '{"goal": "Aprender o básico de FastAPI", "deadline": "2027-01-15", "hours_per_week": 6}'
curl localhost:8002/plans/<id>
```

## Testes e eval

```bash
uv run pytest                              # LLM fake, sem rede
uv run python -m evals.run_eval --pause 30 # chama o LLM de verdade, caso a caso
```

A eval grava cada chamada em `generation_attempts`. Para comparar modelos ou
versões de prompt, troque `LLM_MODEL` ou `PROMPT_VERSION` e consulte:

```sql
SELECT model, prompt_version, outcome, count(*), avg(latency_ms)
FROM generation_attempts GROUP BY 1, 2, 3;
```

## Arquitetura (hexagonal enxuta)

```
app/
  domain/        entidades (StudyPlan, Week, Task), regras de negócio e erros
  ports/         PlanGenerator e PlanRepository (Protocol): os dois pontos de troca
  application/   caso de uso CreatePlan (retries, orçamento de tempo) e prompts
  adapters/      OpenAICompatibleGenerator, FakeGenerator, SqlitePlanRepository, rotas FastAPI
  main.py        composição: escolhe as implementações a partir do .env
```

Fluxo do `POST /plans`: valida a entrada (422, sem gastar token) → chama o LLM
com schema JSON estrito → valida schema → valida regras de negócio → salva.
Falhas de schema, de negócio e erros transitórios dividem um contador único:
no máximo 3 chamadas ao LLM e 90 s por requisição.

| Situação | HTTP | `error.code` |
|---|---|---|
| Entrada inválida | 422 | padrão do FastAPI |
| Timeout do LLM | 504 | `llm_timeout` |
| Rate limit / cota | 503 | `llm_rate_limited` / `llm_quota_exhausted` |
| Provedor fora, recusa, saída inválida após 3 tentativas | 502 | `llm_provider_error` / `llm_refused` / `llm_invalid_output` |
| Chave inválida ou requisição rejeitada pelo provedor | 500 | `llm_config_error` / `llm_bad_request` |
| Plano inexistente | 404 | `plan_not_found` |
