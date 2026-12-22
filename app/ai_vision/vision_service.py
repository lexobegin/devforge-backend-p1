# app/ai_vision/vision_service.py
"""
Servicio orquestador del reconocimiento de bocetos/imágenes de diagramas.

Dos modos de operación:

1. **LLM de visión (recomendado)** — si hay proveedor configurado
   (`AI_PROVIDER != internal` y `AI_API_KEY`), la imagen se envía a un
   modelo multimodal (GPT-4o, GLM-4V, Gemini vía API compatible, etc.)
   con un prompt estricto que devuelve JSON con TODAS las clases
   (nombre, atributos, operaciones), relaciones (tipo, multiplicidades,
   roles) y la clase de asociación/tabla intermedia si la hubiera.

2. **Pipeline local (fallback)** — OpenCV + OCR + heurísticas
   (`sketch_recognition` + `uml_reconstructor`). Se usa cuando no hay
   proveedor configurado o cuando el LLM falla.

En ambos casos la salida es un `VisionReconocimientoResponse` con la
estructura lista para que el cliente la inserte en el diagrama.
"""

import logging
from typing import Any

from app.core.exceptions import AIServiceError, BadRequestError
from app.schemas.ia_schema import VisionReconocimientoResponse

logger = logging.getLogger("devforge.ai_vision")

_MIME_POR_EXT = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}


class VisionService:
    """Servicio de IA de visión para bocetos de diagramas."""

    def __init__(self) -> None:
        self._reconstructor = None
        self._recognizer = None

    # ------------------------------------------------------------------
    # API pública
    # ------------------------------------------------------------------
    async def reconocer_boceto(
        self,
        *,
        imagen_bytes: bytes,
        nombre_archivo: str = "boceto",
        idioma: str = "es",
    ) -> VisionReconocimientoResponse:
        """
        Ejecuta el reconocimiento completo con AUTO-DETECCIÓN online/offline:

        1. NUBE  — proveedor configurado + internet → modelo multimodal
                   (GPT-4o, Gemini, GLM-4V, qwen-vl vía OpenRouter…).
        2. LOCAL — Ollama local (gratis, sin clave) con modelo de visión.
        3. INTERNO — pipeline local OpenCV + OCR + heurísticas.
        """
        if not imagen_bytes:
            raise BadRequestError("La imagen está vacía")

        from app.ai.provider import resolver_cliente_ia

        cliente, modo, detalle = resolver_cliente_ia(requiere_vision=True)
        if cliente is not None:
            try:
                logger.info("IA visión usando %s (%s)", modo, detalle)
                return await self._reconocer_con_llm(
                    cliente,
                    imagen_bytes=imagen_bytes,
                    nombre_archivo=nombre_archivo,
                )
            except Exception as exc:
                logger.warning(
                    "IA %s de visión falló (%s); se usa el pipeline local",
                    modo,
                    exc,
                )

        return self._reconocer_local(
            imagen_bytes=imagen_bytes, idioma=idioma
        )

    # ------------------------------------------------------------------
    # Modo 1: LLM de visión
    # ------------------------------------------------------------------
    async def _reconocer_con_llm(
        self,
        cliente: Any,
        *,
        imagen_bytes: bytes,
        nombre_archivo: str,
    ) -> VisionReconocimientoResponse:
        from app.ai.uml_prompts import (
            PROMPT_SISTEMA_VISION,
            extraer_json,
            normalizar_diagrama_ia,
        )

        ext = _extension_de(nombre_archivo)
        mime = _MIME_POR_EXT.get(ext, "image/png")

        contenido = await cliente.vision_json(
            PROMPT_SISTEMA_VISION,
            "Reconstruye este diagrama de clases UML en JSON. "
            "Transcribe TODAS las clases con sus atributos y operaciones, "
            "y TODAS las relaciones con sus multiplicidades.",
            imagen_bytes=imagen_bytes,
            mime=mime,
        )

        data = extraer_json(contenido)
        if data is None:
            raise AIServiceError("La IA de visión no devolvió JSON válido")

        diagrama, advertencias = normalizar_diagrama_ia(data)

        clases = diagrama.get("clases", [])
        relaciones = diagrama.get("relaciones", [])

        return VisionReconocimientoResponse(
            exito=len(clases) > 0,
            confianza=self._confianza_llm(clases, relaciones, advertencias),
            diagrama_reconstruido={
                "clases": clases,
                "relaciones": relaciones,
            },
            advertencias=advertencias,
            imagen_procesada_url=None,
        )

    @staticmethod
    def _confianza_llm(
        clases: list[dict[str, Any]],
        relaciones: list[dict[str, Any]],
        advertencias: list[str],
    ) -> float:
        """
        Confianza heurística del resultado LLM: alta cuando hay varias
        clases con miembros y relaciones, y penalizada por advertencias.
        """
        if not clases:
            return 0.0
        factor_clases = min(len(clases) / 4.0, 1.0)
        con_miembros = sum(
            1
            for c in clases
            if c.get("atributos") or c.get("operaciones")
        )
        factor_miembros = con_miembros / len(clases) if clases else 0.0
        factor_relaciones = (
            1.0 if relaciones else (0.4 if len(clases) == 1 else 0.0)
        )
        penalidad = min(len(advertencias) * 0.05, 0.3)
        confianza = (
            factor_clases * 0.35
            + factor_miembros * 0.35
            + factor_relaciones * 0.30
        ) - penalidad
        return round(min(max(confianza, 0.05), 0.98), 3)

    # ------------------------------------------------------------------
    # Modo 2: pipeline local (OpenCV + OCR)
    # ------------------------------------------------------------------
    def _reconocer_local(
        self, *, imagen_bytes: bytes, idioma: str
    ) -> VisionReconocimientoResponse:
        # Imports diferidos: si OpenCV/NumPy no están instalados, el módulo
        # arranca igual y solo falla al invocar el reconocimiento.
        try:
            from app.ai_vision.sketch_recognition import SketchRecognizer
            from app.ai_vision.uml_reconstructor import UMLReconstructor
        except ImportError as exc:
            raise AIServiceError(
                "No hay proveedor de IA de visión configurado y las "
                "dependencias de visión local no están instaladas. "
                "Configura AI_PROVIDER/AI_API_KEY o instala opencv, "
                f"pytesseract y tesseract-ocr. Detalle: {exc}"
            ) from exc

        try:
            deteccion = SketchRecognizer().detectar(
                imagen_bytes, idioma=idioma
            )
        except RuntimeError as exc:
            raise AIServiceError(str(exc)) from exc
        except ValueError as exc:
            raise BadRequestError(str(exc)) from exc
        except Exception as exc:
            logger.exception("Error en detección de boceto")
            raise AIServiceError(
                f"Error inesperado al procesar la imagen: {exc}"
            ) from exc

        try:
            diagrama = UMLReconstructor().reconstruir(deteccion)
        except Exception as exc:
            logger.exception("Error en reconstrucción UML")
            raise AIServiceError(
                f"Error inesperado al reconstruir el diagrama: {exc}"
            ) from exc

        clases = diagrama.get("clases", [])
        relaciones = diagrama.get("relaciones", [])

        return VisionReconocimientoResponse(
            exito=len(clases) > 0,
            confianza=self._calcular_confianza(deteccion, diagrama),
            diagrama_reconstruido={
                "clases": clases,
                "relaciones": relaciones,
            },
            advertencias=diagrama.get("advertencias", []),
            imagen_procesada_url=None,
        )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _calcular_confianza(
        self, deteccion: Any, diagrama: dict[str, Any]
    ) -> float:
        """
        Confianza aproximada en [0, 1] según:
        - Porcentaje de cajas con texto reconocido
        - Cantidad total de clases detectadas
        - Cantidad de miembros (atributos + operaciones)
        """
        cajas = getattr(deteccion, "cajas", []) or []
        if not cajas:
            return 0.0

        con_texto = sum(1 for c in cajas if c.lineas_texto)
        ratio_texto = con_texto / len(cajas)

        clases = diagrama.get("clases", []) or []
        total_miembros = sum(
            len(c.get("atributos", [])) + len(c.get("operaciones", []))
            for c in clases
        )

        factor_clases = min(len(clases) / 5.0, 1.0)         # 5+ clases → 1.0
        factor_miembros = min(total_miembros / 15.0, 1.0)   # 15+ miembros → 1.0

        confianza = (
            ratio_texto * 0.5
            + factor_clases * 0.3
            + factor_miembros * 0.2
        )
        return round(min(max(confianza, 0.0), 1.0), 3)


def _extension_de(nombre_archivo: str) -> str:
    nombre = (nombre_archivo or "").lower()
    for ext in _MIME_POR_EXT:
        if nombre.endswith(ext):
            return ext
    return ".png"


# ======================================================================
# Instancia por defecto (los routers crean una nueva por request)
# ======================================================================
def get_vision_service() -> VisionService:
    return VisionService()
