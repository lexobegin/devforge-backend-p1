# app/config.py
"""
Configuración central de DevForge AI (backend FastAPI).

Carga las variables de entorno desde el archivo .env correspondiente
al entorno activo (desarrollo o producción) usando Pydantic Settings v2.
"""

from functools import lru_cache
from pathlib import Path
from typing import List, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Configuración tipada de la aplicación.
    Todos los valores se leen desde variables de entorno / archivo .env.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ------------------------------------------------------------------
    # Aplicación
    # ------------------------------------------------------------------
    APP_NAME: str = "DevForge AI"
    APP_ENV: Literal["development", "production", "testing"] = "development"
    APP_DEBUG: bool = True
    APP_VERSION: str = "0.1.0"
    API_V1_PREFIX: str = "/api/v1"

    # ------------------------------------------------------------------
    # Servidor
    # ------------------------------------------------------------------
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    # Dominio público del backend (usado en CORS, docs, generación de URLs)
    BACKEND_PUBLIC_URL: str = "http://localhost:8000"

    # ------------------------------------------------------------------
    # Base de datos (PostgreSQL async)
    # ------------------------------------------------------------------
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_USER: str = "postgres"
    POSTGRES_PASSWORD: str = "12345"
    POSTGRES_DB: str = "devforge_db"

    # Pool de conexiones
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 20
    DB_POOL_TIMEOUT: int = 30
    DB_POOL_RECYCLE: int = 1800
    DB_ECHO: bool = False

    # ------------------------------------------------------------------
    # JWT / Seguridad
    # ------------------------------------------------------------------
    JWT_SECRET_KEY: str = Field(
        default="CHANGE_ME_SUPER_SECRET_KEY",
        description="Clave secreta para firmar JWT. Cambiar en producción.",
    )
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24  # 24 horas
    JWT_REFRESH_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7  # 7 días

    # ------------------------------------------------------------------
    # CORS
    # ------------------------------------------------------------------
    # Lista separada por comas en .env, ej: "http://localhost:5173,https://app.devforge.ai"
    CORS_ORIGINS: List[str] = [
        "http://localhost:5173",
        "http://localhost:3000",
    ]
    CORS_ALLOW_CREDENTIALS: bool = True
    CORS_ALLOW_METHODS: List[str] = ["*"]
    CORS_ALLOW_HEADERS: List[str] = ["*"]

    # ------------------------------------------------------------------
    # WebSocket (colaboración en tiempo real)
    # ------------------------------------------------------------------
    WS_HEARTBEAT_INTERVAL: int = 30          # segundos entre pings
    WS_MAX_CONNECTIONS_PER_DIAGRAMA: int = 50

    # ------------------------------------------------------------------
    # Generación automática de código (Capa 2)
    # ------------------------------------------------------------------
    GENERATED_PROJECTS_DIR: str = "generated_projects"
    GENERATED_BACKEND_GROUP_ID: str = "com.devforge.generated"
    GENERATED_BACKEND_ARTIFACT_PREFIX: str = "backend"
    GENERATED_BACKEND_JAVA_VERSION: str = "17"
    GENERATED_BACKEND_SPRING_BOOT_VERSION: str = "3.2.5"
    GENERATED_BACKEND_POSTGRES_VERSION: str = "15"

    # ------------------------------------------------------------------
    # IA (nube, modo online)
    # ------------------------------------------------------------------
    # "internal" usa los parsers heurísticos locales. Cualquier otro valor
    # (ej. "openai") activa el cliente LLM de app/ai/llm_client.py, que
    # funciona con cualquier API OpenAI-compatible (OpenAI, DeepSeek, GLM,
    # Groq, OpenRouter, Ollama…): solo hay que ajustar AI_BASE_URL.
    #AI_PROVIDER: str = "internal"
    #AI_API_KEY: str = ""
    #AI_BASE_URL: str = "https://api.openai.com/v1"
    #AI_MODEL_TEXT: str = "gpt-4o-mini"
    #AI_MODEL_VISION: str = "gpt-4o"
    #AI_TIMEOUT_SECONDS: int = 60

    AI_PROVIDER: str = "groq"
    AI_API_KEY: str = ""
    AI_BASE_URL: str = "https://api.groq.com/openai/v1"
    AI_MODEL_TEXT: str = "qwen/qwen3.8-27b"
    AI_MODEL_VISION: str = "qwen/qwen3.8-27b"
    AI_TIMEOUT_SECONDS: int = 60

    # ------------------------------------------------------------------
    # IA local (modo offline, gratuita vía Ollama)
    # ------------------------------------------------------------------
    # Ollama expone una API OpenAI-compatible en /v1. Instalar Ollama y:
    #   ollama pull qwen2.5:7b          (texto)
    #   ollama pull qwen2.5vl:7b        (visión: lee diagramas en imágenes)
    # El backend la usa automáticamente cuando no hay clave de nube o no
    # hay conexión a internet.
    AI_LOCAL_BASE_URL: str = "http://localhost:11434/v1"
    AI_LOCAL_MODEL_TEXT: str = "qwen2.5:7b"
    AI_LOCAL_MODEL_VISION: str = "qwen2.5vl:7b"
    AI_LOCAL_TIMEOUT_SECONDS: int = 300
    # Sonda de conectividad (segundos). 0 = desactivar la detección online/offline.
    AI_NET_PROBE_SECONDS: int = 2

    # ------------------------------------------------------------------
    # Almacenamiento / archivos
    # ------------------------------------------------------------------
    UPLOAD_DIR: str = "uploads"
    MAX_UPLOAD_SIZE_MB: int = 20
    EXPORT_DIR: str = "exports"

    # ------------------------------------------------------------------
    # Logging
    # ------------------------------------------------------------------
    LOG_LEVEL: str = "INFO"
    LOG_FORMAT: str = "%(asctime)s | %(levelname)s | %(name)s | %(message)s"

    # ------------------------------------------------------------------
    # Validadores
    # ------------------------------------------------------------------
    @field_validator("CORS_ORIGINS", "CORS_ALLOW_METHODS", "CORS_ALLOW_HEADERS", mode="before")
    @classmethod
    def _split_comma_separated(cls, value):
        """Permite definir listas como cadena separada por comas en el .env."""
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    # ------------------------------------------------------------------
    # Propiedades derivadas
    # ------------------------------------------------------------------
    @property
    def DATABASE_URL(self) -> str:
        """URL async (asyncpg) para SQLAlchemy."""
        return (
            f"postgresql+asyncpg://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )

    @property
    def DATABASE_URL_SYNC(self) -> str:
        """URL sync (psycopg2) — útil para Alembic."""
        return (
            f"postgresql://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )

    @property
    def IS_PRODUCTION(self) -> bool:
        return self.APP_ENV == "production"

    @property
    def BASE_DIR(self) -> Path:
        """Raíz del proyecto backend (carpeta que contiene `app/`)."""
        return Path(__file__).resolve().parent.parent

    @property
    def EXPORT_DIR_ABS(self) -> Path:
        """Carpeta de exports SIEMPRE anclada a la raíz del backend.
        Evita que la ruta dependa del cwd del proceso (uvicorn, gunicorn,
        systemd, etc.) y que los archivos exportados "desaparezcan".
        """
        return (self.BASE_DIR / self.EXPORT_DIR).resolve()

    @property
    def UPLOAD_DIR_ABS(self) -> Path:
        return (self.BASE_DIR / self.UPLOAD_DIR).resolve()


@lru_cache
def get_settings() -> Settings:
    """Devuelve una instancia cacheada de Settings."""
    return Settings()


# Alias cómodo para importar directo
settings = get_settings()