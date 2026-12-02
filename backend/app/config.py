from functools import lru_cache
from urllib.parse import urlsplit

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")
    database_url: str = "sqlite:///./nexus.db"
    checkpoint_path: str = "./nexus-checkpoints.db"
    secret_key: str = "local-development-only-change-this-key"
    environment: str = "development"
    frontend_url: str = "http://localhost:3000"
    llm_provider: str = "ollama"
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5:1.5b"
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    inference_timeout_seconds: float = Field(90, ge=1, le=300)
    model_context: int = Field(4096, ge=2048, le=32768)
    embedding_model: str = "hashing"
    chunk_size: int = Field(750, ge=300, le=2000)
    search_api_key: str = ""

    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = "http://localhost:3000/api/integrations/google/callback"
    integration_key: str = ""
    github_client_id: str = ""
    github_client_secret: str = ""
    sandbox_url: str = ""
    sandbox_token: str = ""
    max_agent_steps: int = Field(15, ge=1, le=20)
    tool_timeout_seconds: float = Field(30, ge=1, le=120)
    max_upload_mb: int = Field(20, ge=1, le=40)
    max_documents: int = Field(40, ge=1, le=200)
    max_daily_tasks: int = Field(100, ge=1, le=1000)
    demo_mode: bool = False
    demo_daily_tasks: int = Field(12, ge=1, le=40)
    memory_retention_days: int = Field(90, ge=1, le=3650)
    auto_migrate: bool = True

    @model_validator(mode="after")
    def deployment_config(self):
        if self.llm_provider not in {"ollama", "openai-compatible", "tools"}:
            raise ValueError("LLM_PROVIDER must be ollama, openai-compatible or tools")
        if self.llm_provider == "openai-compatible" and not all(
            (self.llm_base_url, self.llm_api_key, self.llm_model)
        ):
            raise ValueError("Set LLM_BASE_URL, LLM_API_KEY and LLM_MODEL")
        if self.sandbox_url and (urlsplit(self.sandbox_url).scheme != "https" or not self.sandbox_token):
            raise ValueError("The sandbox requires HTTPS and an API token")
        if self.environment == "production":
            if len(self.secret_key) < 32 or self.secret_key.startswith("local-development"):
                raise ValueError("Production requires a random SECRET_KEY")
            if not self.frontend_url.startswith("https://"):
                raise ValueError("Production FRONTEND_URL requires HTTPS")
            endpoint = self.ollama_base_url if self.llm_provider == "ollama" else self.llm_base_url
            if endpoint:
                host = urlsplit(endpoint).hostname or ""
                if host in {"localhost", "127.0.0.1", "::1"} or not (
                    endpoint.startswith("https://") or host.endswith(".railway.internal")
                ):
                    raise ValueError("Production inference requires private Railway networking or HTTPS")
        return self

    @property
    def model(self):
        return self.llm_model if self.llm_provider == "openai-compatible" else self.ollama_model

    @property
    def postgres(self):
        return self.database_url.startswith(("postgres://", "postgresql"))

    @property
    def sqlalchemy_url(self):
        if self.postgres:
            return "postgresql+psycopg://" + self.database_url.split("://", 1)[1]
        return self.database_url

    @property
    def psycopg_url(self):
        return "postgresql://" + self.database_url.split("://", 1)[1]


@lru_cache
def settings():
    return Settings()
