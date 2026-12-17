# app/ai/__init__.py
"""
Módulo de IA conversacional / LLM (texto y visión).

Contiene:
- llm_client: cliente OpenAI-compatible (OpenAI, DeepSeek, GLM, Groq, Ollama…)
- uml_prompts: prompts de sistema + normalización de la salida JSON a la
  estructura neutral de DevForge (clases / atributos / operaciones /
  relaciones).

La IA de visión (boceto→diagrama) sigue viviendo en `app/ai_vision/`, pero
ahora puede delegar en este módulo cuando hay un proveedor LLM configurado.
"""

from app.ai.llm_client import LLMClient
from app.ai.uml_prompts import (
    PROMPT_SISTEMA_VISION,
    PROMPT_SISTEMA_TEXTO,
    normalizar_diagrama_ia,
    extraer_json,
)

__all__ = [
    "LLMClient",
    "PROMPT_SISTEMA_VISION",
    "PROMPT_SISTEMA_TEXTO",
    "normalizar_diagrama_ia",
    "extraer_json",
]
