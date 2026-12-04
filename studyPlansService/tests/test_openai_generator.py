"""Tradução dos erros HTTP do provedor para os erros do domínio, sem rede."""

import httpx
import openai
import pytest

from app.adapters.openai_generator import OpenAICompatibleGenerator
from app.domain import errors


def generator(handler) -> OpenAICompatibleGenerator:
    gen = OpenAICompatibleGenerator(base_url="https://api.groq.com/openai/v1", api_key="k",
                                    model="m", temperature=0.2)
    gen.client = openai.OpenAI(base_url="https://api.groq.com/openai/v1", api_key="k", max_retries=0,
                               http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    return gen


def call(gen):
    return gen.generate([{"role": "user", "content": "oi"}], {"type": "object"}, max_tokens=10, timeout_s=5)


def test_sucesso_e_usage():
    def ok(req):
        return httpx.Response(200, json={
            "id": "1", "object": "chat.completion", "created": 0, "model": "m",
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": "{}"}}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 7, "total_tokens": 12}})
    r = call(generator(ok))
    assert r.content == "{}" and r.prompt_tokens == 5 and r.completion_tokens == 7
    assert generator(ok).provider == "api.groq.com"


@pytest.mark.parametrize("status,body,headers,expected", [
    (429, "Rate limit reached ... tokens per minute (TPM)", {"retry-after": "3"}, errors.LLMRateLimited),
    (429, "Rate limit reached ... tokens per day (TPD)", {}, errors.LLMQuotaExhausted),
    (401, "invalid api key", {}, errors.LLMConfigError),
    (402, "insufficient credits", {}, errors.LLMQuotaExhausted),
    (400, "model not found", {}, errors.LLMBadRequest),
    (503, "overloaded", {}, errors.LLMProviderError),
])
def test_mapeamento_de_erros(status, body, headers, expected):
    gen = generator(lambda req: httpx.Response(status, json={"error": {"message": body}}, headers=headers))
    with pytest.raises(expected) as exc:
        call(gen)
    if expected is errors.LLMRateLimited:
        assert exc.value.retry_after == 3


def test_timeout():
    def boom(req):
        raise httpx.ReadTimeout("lento", request=req)
    with pytest.raises(errors.LLMTimeout):
        call(generator(boom))
