"""Erros de geração. O adapter de LLM traduz erros do SDK para estes; a API
traduz estes para HTTP. Assim nem o caso de uso nem o domínio conhecem o SDK."""


class GenerationError(Exception):
    code = "llm_provider_error"
    status = 502
    message = "Falha no provedor de IA."
    transient = False  # pode tentar de novo?

    def __init__(self, detail: str = "", retry_after: float | None = None):
        super().__init__(detail or self.message)
        self.detail = detail
        self.retry_after = retry_after


class LLMTimeout(GenerationError):
    code, status, transient = "llm_timeout", 504, True
    message = "O modelo demorou demais para responder. Tente de novo."


class LLMRateLimited(GenerationError):
    code, status, transient = "llm_rate_limited", 503, True
    message = "Limite do provedor atingido. Tente novamente em alguns segundos."


class LLMQuotaExhausted(GenerationError):
    code, status = "llm_quota_exhausted", 503
    message = "Cota diária do provedor esgotada."


class LLMProviderError(GenerationError):
    code, status, transient = "llm_provider_error", 502, True


class LLMRefused(GenerationError):
    code, status = "llm_refused", 502
    message = "O modelo se recusou a gerar o plano."


class LLMConfigError(GenerationError):
    code, status = "llm_config_error", 500
    message = "Erro de configuração do servidor."


class LLMBadRequest(GenerationError):
    code, status = "llm_bad_request", 500
    message = "Erro de configuração do servidor."


class LLMInvalidOutput(GenerationError):
    code, status = "llm_invalid_output", 502
    message = "Não foi possível gerar um plano válido."


# outcome gravado em generation_attempts para cada erro do provedor
OUTCOME_BY_ERROR = {
    LLMTimeout: "timeout",
    LLMRateLimited: "rate_limited",
    LLMQuotaExhausted: "quota_exhausted",
    LLMProviderError: "provider_error",
    LLMRefused: "refused",
    LLMConfigError: "config_error",
    LLMBadRequest: "bad_request",
}
