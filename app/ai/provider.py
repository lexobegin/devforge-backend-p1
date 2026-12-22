# app/ai/provider.py
"""
Resolución AUTOMÁTICA del proveedor de IA (online / offline).

El frontend de DevForge debe funcionar tanto con internet como sin él, así
que la IA se resuelve con esta cadena (de mejor a peor):

1. NUBE (online)   — `AI_PROVIDER != "internal"` y `AI_API_KEY` configurada.
                     Cualquier API OpenAI-compatible: Gemini, Groq, OpenRouter,
                     GLM, DeepSeek, OpenAI…
                     Solo se usa si hay salida a internet (sonda rápida).
2. LOCAL (offline) — Ollama en `AI_LOCAL_BASE_URL` (gratuito, sin clave).
                     Modelos sugeridos: qwen2.5:7b (texto) y
                     qwen2.5vl:7b / llama3.2-vision (visión).
3. INTERNO         — parsers heurísticos locales (chat) y OCR local (imagen).
                     No requiere internet ni claves; calidad básica.

`estado_ia()` alimenta el endpoint `GET /api/v1/ia/estado` para que la UI
muestre en qué modo está operando la IA.

Las sondas de red se cachean unos segundos para no penalizar cada request.
"""

import logging
import socket
import time
from typing import Any, Optional
from urllib.parse import urlparse

logger = logging.getLogger("devforge.ai.provider")

# ----------------------------------------------------------------------
# Perfiles de proveedores OpenAI-compatibles (modo online)
# ----------------------------------------------------------------------
# Con AI_PROVIDER=<clave> basta (solo falta AI_API_KEY). Si el usuario
# además define AI_BASE_URL / AI_MODEL_TEXT / AI_MODEL_VISION en el .env,
# esos valores personales tienen prioridad sobre el preset.
#
# Los modelos gratis de cada plataforma rotan con el tiempo; por eso
# llm_client.py además AUTO-DESCUBRE un modelo alternativo consultando
# /models si el configurado devuelve 404.
_PERFILES_PROVEEDOR: dict[str, dict[str, str]] = {
    "groq": {
        "base_url": "https://api.groq.com/openai/v1",
        "model_text": "llama-3.1-8b-instant",
        "model_vision": "meta-llama/llama-4-scout-17b-16e-instruct",
        "notas": (
            "Groq — gratuito con límites (≈30 req/min, 1k req/día según "
            "modelo). Clave: https://console.groq.com/keys"
        ),
    },
    "modelscope": {
        "base_url": "https://api-inference.modelscope.cn/v1",
        "model_text": "Qwen/Qwen2.5-72B-Instruct",
        "model_vision": "Qwen/Qwen2.5-VL-72B-Instruct",
        "notas": (
            "ModelScope Studio — inferencia gratuita con límites diarios. "
            "Token: https://modelscope.cn/my/myaccesstoken"
        ),
    },
    "openai": {
        "base_url": "https://api.openai.com/v1",
        "model_text": "gpt-4o-mini",
        "model_vision": "gpt-4o",
        "notas": "OpenAI — de pago.",
    },
    "openrouter": {
        "base_url": "https://openrouter.ai/api/v1",
        "model_text": "openai/gpt-oss-120b",
        "model_vision": "qwen/qwen2.5-vl-72b-instruct",
        "notas": (
            "OpenRouter — varios modelos ':free' sin costo. "
            "Clave: https://openrouter.ai/keys"
        ),
    },
    "deepseek": {
        "base_url": "https://api.deepseek.com/v1",
        "model_text": "deepseek-chat",
        "model_vision": "deepseek-chat",
        "notas": "DeepSeek — de pago (barato).",
    },
}

# Valores "genéricos" por defecto en config.py: si siguen intactos, se
# considera que el usuario NO personalizó base/modelos y se aplican los
# del perfil elegido.
_GENERICO_BASE_URL = "https://api.openai.com/v1"
_GENERICO_MODEL_TEXT = "gpt-4o-mini"
_GENERICO_MODEL_VISION = "gpt-4o"


def perfil_proveedor() -> dict[str, Any]:
    """
    Devuelve la configuración EFECTIVA del proveedor de nube:
    {proveedor, base_url, model_text, model_vision, notas, preset_aplicado}
    """
    from app.config import settings

    nombre = (settings.AI_PROVIDER or "internal").strip().lower()
    perfil = _PERFILES_PROVEEDOR.get(nombre)

    base_url = settings.AI_BASE_URL
    model_text = settings.AI_MODEL_TEXT
    model_vision = settings.AI_MODEL_VISION
    preset_aplicado = False

    if perfil:
        # Aplicar el preset SOLO donde el usuario no puso valores propios
        if base_url == _GENERICO_BASE_URL:
            base_url = perfil["base_url"]
            preset_aplicado = True
        if model_text == _GENERICO_MODEL_TEXT:
            model_text = perfil["model_text"]
            preset_aplicado = True
        if model_vision == _GENERICO_MODEL_VISION:
            model_vision = perfil["model_vision"]
            preset_aplicado = True

    return {
        "proveedor": nombre,
        "base_url": base_url,
        "model_text": model_text,
        "model_vision": model_vision,
        "notas": (perfil or {}).get("notas"),
        "preset_aplicado": preset_aplicado,
    }

# ----------------------------------------------------------------------
# Cache de sondas (evita sondear en cada request)
# ----------------------------------------------------------------------
_TTL_SEGUNDOS = 15.0
_cache: dict[str, tuple[float, Any]] = {}


def _cache_get(clave: str) -> Any:
    dato = _cache.get(clave)
    if dato and (time.monotonic() - dato[0]) < _TTL_SEGUNDOS:
        return dato[1]
    return None


def _cache_set(clave: str, valor: Any) -> Any:
    _cache[clave] = (time.monotonic(), valor)
    return valor


# ----------------------------------------------------------------------
# Sondas de conectividad
# ----------------------------------------------------------------------
def hay_internet(*, forzar: bool = False) -> bool:
    """
    True si hay salida a internet. Sondea el host del AI_BASE_URL
    configurado (fallback 1.1.1.1:53). Resultado cacheado 15 s.
    """
    if not forzar:
        cached = _cache_get("internet")
        if cached is not None:
            return bool(cached)

    from app.config import settings

    timeout = max(settings.AI_NET_PROBE_SECONDS, 0)
    if timeout == 0:
        # Detección desactivada: asumir que sí hay (el intento real de LLM
        # tiene su propio timeout y cae al fallback si falla).
        return True

    host = urlparse(perfil_proveedor()["base_url"]).hostname or "1.1.1.1"
    puerto = urlparse(perfil_proveedor()["base_url"]).port or 443
    try:
        socket.create_connection((host, puerto), timeout=timeout).close()
        return bool(_cache_set("internet", True))
    except OSError:
        return bool(_cache_set("internet", False))


def ollama_disponible(*, forzar: bool = False) -> bool:
    """True si hay un Ollama local respondiendo en AI_LOCAL_BASE_URL."""
    if not forzar:
        cached = _cache_get("ollama")
        if cached is not None:
            return bool(cached)

    from app.config import settings

    base = settings.AI_LOCAL_BASE_URL.rstrip("/")
    try:
        import httpx

        resp = httpx.get(f"{base}/models", timeout=2.0)
        ok = resp.status_code < 500
        return bool(_cache_set("ollama", ok))
    except Exception:
        return bool(_cache_set("ollama", False))


# ----------------------------------------------------------------------
# Construcción de clientes
# ----------------------------------------------------------------------
def cliente_nube() -> Optional[Any]:
    """
    Cliente LLM de nube, o None si no está configurado
    (AI_PROVIDER == "internal" o falta AI_API_KEY).
    Usa el perfil efectivo (preset de Groq / ModelScope / … si aplica).
    """
    from app.ai.llm_client import LLMClient
    from app.config import settings

    proveedor = (settings.AI_PROVIDER or "internal").strip().lower()
    if proveedor == "internal" or not settings.AI_API_KEY:
        return None

    perfil = perfil_proveedor()
    return LLMClient(
        api_key=settings.AI_API_KEY,
        base_url=perfil["base_url"],
        model_text=perfil["model_text"],
        model_vision=perfil["model_vision"],
    )


def cliente_local() -> Optional[Any]:
    """
    Cliente LLM local (Ollama, API OpenAI-compatible), o None si Ollama
    no está corriendo.
    """
    if not ollama_disponible():
        return None

    from app.ai.llm_client import LLMClient
    from app.config import settings

    return LLMClient(
        api_key="ollama",
        base_url=settings.AI_LOCAL_BASE_URL,
        model_text=settings.AI_LOCAL_MODEL_TEXT,
        model_vision=settings.AI_LOCAL_MODEL_VISION,
        timeout=settings.AI_LOCAL_TIMEOUT_SECONDS,
    )


def resolver_cliente_ia(
    *, requiere_vision: bool = False
) -> tuple[Optional[Any], str, str]:
    """
    Devuelve (cliente, modo, detalle):

    - cliente: instancia LLMClient lista para usar, o None si hay que usar
      los parsers internos.
    - modo:    "nube" | "local" | "interno"
    - detalle: texto breve para logs/UI (proveedor y modelo elegido).

    Orden: nube (si hay clave e internet) → local (Ollama) → interno.
    Con `requiere_vision=True` evita la nube si el modelo de visión no está
    definido, y evita Ollama si su modelo de visión está vacío.
    """
    from app.config import settings

    # 1) Nube
    nube = cliente_nube()
    if nube is not None:
        if hay_internet():
            perfil = perfil_proveedor()
            modelo = (
                perfil["model_vision"]
                if requiere_vision
                else perfil["model_text"]
            )
            if modelo:
                return (
                    nube,
                    "nube",
                    f"{perfil['proveedor']}:{modelo}",
                )
        logger.info(
            "IA nube configurada pero sin internet; se intenta IA local"
        )

    # 2) Local (Ollama)
    local = cliente_local()
    if local is not None:
        modelo = (
            settings.AI_LOCAL_MODEL_VISION
            if requiere_vision
            else settings.AI_LOCAL_MODEL_TEXT
        )
        if modelo:
            return (local, "local", f"ollama:{modelo}")

    # 3) Interno
    return (None, "interno", "parsers_locales")


def estado_ia() -> dict[str, Any]:
    """
    Estado actual de la IA para la UI:
    {
      "modo": "nube" | "local" | "interno",
      "proveedor": "openai", "modelo_texto": ..., "modelo_vision": ...,
      "internet_disponible": bool,
      "ollama_disponible": bool,
      "api_key_configurada": bool,
      "detalle": "openai:gpt-4o-mini"
    }
    """
    from app.config import settings

    proveedor = (settings.AI_PROVIDER or "internal").strip().lower()
    api_key_configurada = bool(settings.AI_API_KEY) and proveedor != "internal"
    internet = hay_internet()
    ollama = ollama_disponible()

    cliente, modo, detalle = resolver_cliente_ia()
    del cliente  # solo nos interesa el modo

    perfil = perfil_proveedor()

    if modo == "nube":
        modelo_texto = perfil["model_text"]
        modelo_vision = perfil["model_vision"]
        base_url = perfil["base_url"]
    elif modo == "local":
        modelo_texto = settings.AI_LOCAL_MODEL_TEXT
        modelo_vision = settings.AI_LOCAL_MODEL_VISION
        base_url = settings.AI_LOCAL_BASE_URL
    else:
        modelo_texto = None
        modelo_vision = None
        base_url = None

    return {
        "modo": modo,
        "proveedor": perfil["proveedor"] if modo == "nube" else modo,
        "modelo_texto": modelo_texto,
        "modelo_vision": modelo_vision,
        "base_url": base_url,
        "internet_disponible": internet,
        "ollama_disponible": ollama,
        "api_key_configurada": api_key_configurada,
        "detalle": detalle,
        "perfil_notas": perfil["notas"],
        "configuracion": {
            "ai_provider": settings.AI_PROVIDER,
            "ai_base_url": perfil["base_url"],
            "ai_local_base_url": settings.AI_LOCAL_BASE_URL,
            "ai_local_model_text": settings.AI_LOCAL_MODEL_TEXT,
            "ai_local_model_vision": settings.AI_LOCAL_MODEL_VISION,
        },
    }
