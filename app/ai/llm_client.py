# app/ai/llm_client.py
"""
Cliente LLM compatible con la API de OpenAI (chat/completions).

Funciona con cualquier proveedor que exponga un endpoint compatible:
- OpenAI        (https://api.openai.com/v1)
- DeepSeek      (https://api.deepseek.com/v1)
- GLM / Zhipu   (https://open.bigmodel.cn/api/paas/v4)
- Groq          (https://api.groq.com/openai/v1)
- OpenRouter    (https://openrouter.ai/api/v1)
- Ollama local  (http://localhost:11434/v1)

Configuración (variables de entorno / .env):
    AI_PROVIDER=openai          # cualquier valor distinto de "internal"
    AI_API_KEY=sk-...
    AI_BASE_URL=https://api.openai.com/v1
    AI_MODEL_TEXT=gpt-4o-mini
    AI_MODEL_VISION=gpt-4o
    AI_TIMEOUT_SECONDS=60

Notas:
- Se usa `response_format={"type": "json_object"}` cuando el proveedor lo
  soporta; si el servidor responde 400 (no soportado) se reintenta sin él.
- Todas las respuestas se esperan en JSON; `extraer_json()` (en uml_prompts)
  tolera cercas de código markdown y texto adicional.
"""

import asyncio
import base64
import logging
from typing import Any, Optional

import httpx

from app.core.exceptions import AIServiceError

logger = logging.getLogger("devforge.ai.llm")


class LLMClient:
    """Cliente mínimo OpenAI-compatible para texto e imágenes."""

    def __init__(
        self,
        *,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        model_text: Optional[str] = None,
        model_vision: Optional[str] = None,
        timeout: Optional[int] = None,
    ) -> None:
        from app.config import settings

        self.api_key = api_key if api_key is not None else settings.AI_API_KEY
        self.base_url = (
            base_url
            if base_url is not None
            else getattr(settings, "AI_BASE_URL", "https://api.openai.com/v1")
        ).rstrip("/")
        self.model_text = model_text or settings.AI_MODEL_TEXT
        self.model_vision = model_vision or settings.AI_MODEL_VISION
        self.timeout = timeout or settings.AI_TIMEOUT_SECONDS

    # ------------------------------------------------------------------
    # Disponibilidad
    # ------------------------------------------------------------------
    def disponible(self) -> bool:
        """True si hay clave API y el proveedor está habilitado."""
        from app.config import settings

        proveedor = (settings.AI_PROVIDER or "internal").lower()
        return proveedor != "internal" and bool(self.api_key)

    # ------------------------------------------------------------------
    # Chat de texto
    # ------------------------------------------------------------------
    async def chat_json(self, system: str, user: str) -> str:
        """Envía un chat de texto y devuelve el contenido de la respuesta."""
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]
        return await self._completar(messages, modelo=self.model_text)

    # ------------------------------------------------------------------
    # Chat con imagen (visión)
    # ------------------------------------------------------------------
    async def vision_json(
        self,
        system: str,
        user: str,
        *,
        imagen_bytes: bytes,
        mime: str = "image/png",
    ) -> str:
        """
        Envía un prompt + imagen (data URL base64) y devuelve el contenido.
        Compatible con el formato de mensajes multimodales de OpenAI.
        """
        b64 = base64.b64encode(imagen_bytes).decode("ascii")
        messages = [
            {"role": "system", "content": system},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": user},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{mime};base64,{b64}"},
                    },
                ],
            },
        ]
        return await self._completar(messages, modelo=self.model_vision)

    # ------------------------------------------------------------------
    # Núcleo
    # ------------------------------------------------------------------
    async def _completar(
        self, messages: list[dict[str, Any]], *, modelo: str
    ) -> str:
        payload: dict[str, Any] = {
            "model": modelo,
            "messages": messages,
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
        }

        async def _post(p: dict[str, Any]) -> httpx.Response:
            headers = {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            }
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                return await client.post(
                    f"{self.base_url}/chat/completions",
                    json=p,
                    headers=headers,
                )

        try:
            resp = await _post(payload)
        except (httpx.TimeoutException, asyncio.TimeoutError) as exc:
            raise AIServiceError(
                "El proveedor de IA tardó demasiado en responder"
            ) from exc
        except httpx.HTTPError as exc:
            raise AIServiceError(
                f"No se pudo contactar el proveedor de IA: {exc}"
            ) from exc

        # Algunos proveedores no soportan response_format → reintentar sin él
        if resp.status_code == 400 and "response_format" in payload:
            logger.info(
                "Proveedor rechazó response_format json_object; reintentando"
            )
            payload_sin_rf = {k: v for k, v in payload.items()
                              if k != "response_format"}
            resp = await _post(payload_sin_rf)

        # El modelo configurado no existe en el proveedor (rotan seguido en
        # plataformas gratuitas como Groq / ModelScope) → AUTO-DESCUBRIR un
        # modelo alternativo vía GET /models y reintentar UNA vez.
        if resp.status_code == 404:
            es_vision = modelo == self.model_vision
            alternativo = await self._descubrir_modelo_alternativo(
                vision=es_vision
            )
            if alternativo and alternativo != modelo:
                logger.warning(
                    "Modelo '%s' no disponible (404); usando '%s' "
                    "descubierto en /models",
                    modelo,
                    alternativo,
                )
                payload["model"] = alternativo
                resp = await _post(payload)

        if resp.status_code >= 400:
            detalle = resp.text[:500]
            logger.error("LLM %s → HTTP %s: %s", modelo, resp.status_code, detalle)
            raise AIServiceError(
                f"El proveedor de IA devolvió un error (HTTP {resp.status_code})"
            )

        try:
            data = resp.json()
            contenido = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, ValueError) as exc:
            raise AIServiceError(
                "Respuesta del proveedor de IA con formato inesperado"
            ) from exc

        if not contenido or not contenido.strip():
            raise AIServiceError("El proveedor de IA devolvió una respuesta vacía")
        return contenido

    # ------------------------------------------------------------------
    # Auto-descubrimiento de modelos (proveedores gratuitos rotan IDs)
    # ------------------------------------------------------------------
    async def _descubrir_modelo_alternativo(
        self, *, vision: bool = False
    ) -> Optional[str]:
        """
        Consulta GET {base_url}/models y elige un modelo alternativo:
        - visión: busca IDs con pistas multimodales (vl, vision, scout, 4o…)
        - texto:  prefiere IDs con pistas de modelo generalista
        Devuelve None si no pudo listar o no hay candidatos.
        """
        try:
            headers = {"Authorization": f"Bearer {self.api_key}"}
            async with httpx.AsyncClient(timeout=15) as client:
                r = await client.get(f"{self.base_url}/models", headers=headers)
            if r.status_code >= 400:
                return None
            datos = r.json().get("data", []) or []
            ids = [
                str(m.get("id"))
                for m in datos
                if isinstance(m, dict) and m.get("id")
            ]
        except Exception:  # noqa: BLE001 — cualquier fallo → sin alternativa
            return None

        if not ids:
            return None

        if vision:
            claves = ("vl", "vision", "scout", "4o", "multimodal", "image")
            candidatos = [
                i for i in ids if any(k in i.lower() for k in claves)
            ]
        else:
            preferidos = (
                "70b", "32b", "120b", "versatile", "instant", "flash",
                "turbo", "chat",
            )
            candidatos = [
                i for i in ids if any(k in i.lower() for k in preferidos)
            ] or ids

        # Determinista: el primero ordenado alfabéticamente
        return sorted(candidatos)[0] if candidatos else None
