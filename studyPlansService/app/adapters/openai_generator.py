"""Adapter para qualquer API compatível com o SDK da OpenAI (Groq, OpenRouter...).
Trocar de provedor ou modelo é só mudar o .env."""

from typing import Any
from urllib.parse import urlparse

import openai

from app.domain import errors
from app.ports import LLMResponse

_DAILY_MARKERS = ("per day", "tokens per day", "requests per day", "(rpd)", "(tpd)")


def _retry_after(e: openai.APIStatusError) -> float | None:
    value = e.response.headers.get("retry-after")
    try:
        return float(value) if value is not None else None
    except ValueError:
        return None


class OpenAICompatibleGenerator:
    def __init__(self, *, base_url: str, api_key: str, model: str, temperature: float):
        # max_retries=0: o retry é da aplicação, para registrar cada tentativa.
        self.client = openai.OpenAI(base_url=base_url, api_key=api_key, max_retries=0)
        self.provider = urlparse(base_url).hostname or base_url
        self.model = model
        self.temperature = temperature

    def generate(
        self,
        messages: list[dict[str, str]],
        json_schema: dict[str, Any],
        *,
        max_tokens: int,
        timeout_s: float,
    ) -> LLMResponse:
        try:
            completion = self.client.chat.completions.create(
                model=self.model,
                messages=messages,  # type: ignore[arg-type]
                temperature=self.temperature,
                max_completion_tokens=max_tokens,
                response_format={
                    "type": "json_schema",
                    "json_schema": {"name": "study_plan", "strict": True, "schema": json_schema},
                },
                timeout=timeout_s,
            )
        except openai.APITimeoutError as e:
            raise errors.LLMTimeout(str(e)) from e
        except openai.APIConnectionError as e:
            raise errors.LLMProviderError(f"conexão: {e}") from e
        except openai.RateLimitError as e:
            msg = str(e)
            if any(m in msg.lower() for m in _DAILY_MARKERS):
                raise errors.LLMQuotaExhausted(msg) from e
            raise errors.LLMRateLimited(msg, retry_after=_retry_after(e)) from e
        except (openai.AuthenticationError, openai.PermissionDeniedError) as e:
            raise errors.LLMConfigError(str(e)) from e
        except openai.APIStatusError as e:
            if e.status_code == 402:
                raise errors.LLMQuotaExhausted(str(e)) from e
            if e.status_code >= 500:
                raise errors.LLMProviderError(f"{e.status_code}: {e}") from e
            raise errors.LLMBadRequest(f"{e.status_code}: {e}") from e

        choice = completion.choices[0]
        usage = completion.usage
        return LLMResponse(
            content=choice.message.content,
            finish_reason=choice.finish_reason,
            refusal=getattr(choice.message, "refusal", None),
            prompt_tokens=usage.prompt_tokens if usage else None,
            completion_tokens=usage.completion_tokens if usage else None,
        )
