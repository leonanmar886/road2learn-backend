from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuração lida do ambiente / arquivo .env."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    llm_provider: Literal["openai", "fake"] = "openai"
    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_api_key: SecretStr = SecretStr("")
    llm_model: str = "openai/gpt-oss-120b"
    llm_timeout_s: float = 60
    llm_max_retries: int = 2
    llm_temperature: float = 0.2
    request_budget_s: float = 90
    database_url: str = "sqlite:///./data/road2learn.db"
    log_level: str = "INFO"
