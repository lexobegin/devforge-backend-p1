# app/services/ia_service.py
"""
Lógica de negocio del módulo G. IA Asistente (modo online).

Cubre:
- Recibir prompts de voz/texto, persistirlos en `interacciones_ia`, delegar
  en el proveedor de IA (interno o externo) y devolver la acción estructurada
  al cliente para que confirme o aplique.
- Confirmar acciones propuestas (aplicar al diagrama).
- Historial de interacciones por proyecto / diagrama / usuario.

IMPORTANTE: la IA de visión (boceto/imagen) NO vive aquí, vive en
`app/ai_vision/`. Aquí solo cubrimos prompts de voz/texto.
"""

from typing import Any, Optional, Sequence
import logging
import re

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    AIServiceError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from app.models.ia import InteraccionIA
from app.repositories.diagrama_repository import DiagramaRepository
from app.repositories.ia_repository import InteraccionIARepository
from app.repositories.proyecto_repository import (
    MiembroProyectoRepository,
    ProyectoRepository,
)
from app.schemas.ia_schema import (
    AccionIAPropuesta,
    InteraccionIAResponse,
    PromptIARequest,
    RespuestaIA,
)

logger = logging.getLogger("devforge.ia")


def _diagrama_a_acciones(diagrama: dict[str, Any]) -> list[AccionIAPropuesta]:
    """
    Convierte un diagrama normalizado ({"clases": [...], "relaciones": [...]})
    en acciones propuestas que el cliente puede aplicar al confirmar:

    - CREAR_CLASE_COMPLETA: clase con atributos y operaciones anidados.
    - CREAR_RELACION: relación entre dos clases por nombre.

    Esto permite que un solo prompt genere un diagrama completo de
    N clases con sus relaciones, sin perder información.
    """
    acciones: list[AccionIAPropuesta] = []

    for clase in diagrama.get("clases", []):
        n_attrs = len(clase.get("atributos", []))
        n_ops = len(clase.get("operaciones", []))
        detalle = []
        if n_attrs:
            detalle.append(f"{n_attrs} atributo(s)")
        if n_ops:
            detalle.append(f"{n_ops} operación(es)")
        desc = f"Crear la clase {clase['nombre']}"
        if detalle:
            desc += " con " + " y ".join(detalle)
        acciones.append(
            AccionIAPropuesta(
                tipo="CREAR_CLASE_COMPLETA",
                payload={
                    "nombre": clase["nombre"],
                    "es_abstracta": clase.get("es_abstracta", False),
                    "estereotipo": clase.get("estereotipo"),
                    "pos_x": clase.get("pos_x"),
                    "pos_y": clase.get("pos_y"),
                    "atributos": clase.get("atributos", []),
                    "operaciones": clase.get("operaciones", []),
                },
                descripcion=desc,
            )
        )

    for rel in diagrama.get("relaciones", []):
        desc = f"Crear relación {rel['tipo']} {rel['origen']} → {rel['destino']}"
        if rel.get("clase_asociacion"):
            desc += f" (clase de asociación: {rel['clase_asociacion']})"
        acciones.append(
            AccionIAPropuesta(
                tipo="CREAR_RELACION",
                payload={
                    "origen": rel["origen"],
                    "destino": rel["destino"],
                    "tipo": rel["tipo"],
                    "multiplicidad_origen": rel.get("multiplicidad_origen"),
                    "multiplicidad_destino": rel.get("multiplicidad_destino"),
                    "nombre_asociacion": rel.get("nombre_asociacion"),
                    "rol_origen": rel.get("rol_origen"),
                    "rol_destino": rel.get("rol_destino"),
                    "clase_asociacion": rel.get("clase_asociacion"),
                },
                descripcion=desc,
            )
        )

    return acciones


class IAService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.interacciones = InteraccionIARepository(db)
        self.diagramas = DiagramaRepository(db)
        self.proyectos = ProyectoRepository(db)
        self.miembros = MiembroProyectoRepository(db)

    # ==================================================================
    # PROMPTS DE VOZ / TEXTO
    # ==================================================================
    async def procesar_prompt(
        self,
        proyecto_id: int,
        datos: PromptIARequest,
        *,
        usuario_id: int,
    ) -> RespuestaIA:
        """
        Procesa un prompt de voz/texto (modo online):
        1) Verifica permisos del usuario en el proyecto / diagrama.
        2) Persiste la interacción en `interacciones_ia`.
        3) Delega en el proveedor de IA para obtener la respuesta y las
           acciones propuestas.
        4) Devuelve la respuesta al cliente SIN aplicar los cambios
           (el cliente debe confirmar con `confirmar_acciones`).
        """
        # Verificación de permisos
        await self._require_editor_en_proyecto(proyecto_id, usuario_id)

        if datos.id_diagrama is not None:
            diagrama = await self.diagramas.get_by_id(datos.id_diagrama)
            if diagrama is None or diagrama.id_proyecto != proyecto_id:
                raise ValidationError(
                    "El diagrama indicado no pertenece a este proyecto"
                )

        # Persistir la interacción (sin acciones aplicadas todavía)
        interaccion = InteraccionIA(
            id_proyecto=proyecto_id,
            id_diagrama=datos.id_diagrama,
            id_usuario=usuario_id,
            canal=datos.canal,
            texto_prompt=datos.texto_prompt.strip(),
            respuesta_ia=None,
            accion_aplicada=False,
        )
        interaccion = await self.interacciones.create(interaccion)

        # Llamar al proveedor de IA
        try:
            resultado = await self._invocar_proveedor_ia(
                prompt=interaccion.texto_prompt,
                contexto=datos.contexto or {},
                canal=datos.canal,
            )
        except AIServiceError:
            # Persistimos el fallo para auditoría
            interaccion.respuesta_ia = {"error": "AI_PROVIDER_FAILED"}
            await self.interacciones.update(interaccion)
            await self.db.commit()
            raise

        # Guardar la respuesta cruda en la interacción
        interaccion.respuesta_ia = {
            "texto_respuesta": resultado.get("texto_respuesta", ""),
            "acciones_propuestas": [
                a.model_dump() for a in resultado.get("acciones_propuestas", [])
            ],
        }
        await self.interacciones.update(interaccion)
        await self.db.commit()
        await self.db.refresh(interaccion)

        return RespuestaIA(
            texto_respuesta=interaccion.respuesta_ia["texto_respuesta"],
            acciones_propuestas=[
                AccionIAPropuesta(**a)
                for a in interaccion.respuesta_ia["acciones_propuestas"]
            ],
            requiere_confirmacion=True,
        )

    async def confirmar_acciones(
        self,
        interaccion_id: int,
        indices: list[int],
        *,
        usuario_id: int,
    ) -> InteraccionIAResponse:
        """
        Marca como aplicadas las acciones de una interacción.
        El cliente ya aplicó los cambios al diagrama vía WS; este método
        solo deja constancia de que la acción fue aplicada y por quién.
        """
        interaccion = await self.interacciones.get_by_id(interaccion_id)
        if interaccion is None:
            raise NotFoundError("Interacción no encontrada")

        if interaccion.id_usuario != usuario_id:
            raise ForbiddenError(
                "Solo el autor de la interacción puede confirmar sus acciones"
            )

        if not interaccion.respuesta_ia:
            raise ValidationError(
                "La interacción no tiene acciones propuestas para confirmar"
            )

        propuestas = interaccion.respuesta_ia.get("acciones_propuestas", [])
        if not indices:
            indices = list(range(len(propuestas)))

        # Validar índices
        for idx in indices:
            if idx < 0 or idx >= len(propuestas):
                raise ValidationError(f"Índice de acción inválido: {idx}")

        # Marcar como aplicadas
        interaccion.accion_aplicada = True
        interaccion.respuesta_ia["acciones_aplicadas"] = indices

        await self.interacciones.update(interaccion)
        await self.db.commit()
        await self.db.refresh(interaccion)
        return InteraccionIAResponse.model_validate(interaccion)

    # ==================================================================
    # HISTORIAL
    # ==================================================================
    async def listar_por_diagrama(
        self,
        diagrama_id: int,
        *,
        usuario_id: int,
        skip: int = 0,
        limit: int = 50,
    ) -> Sequence[InteraccionIAResponse]:
        diagrama = await self.diagramas.get_by_id(diagrama_id)
        if diagrama is None:
            raise NotFoundError("Diagrama no encontrado")
        await self._require_miembro_en_proyecto(diagrama.id_proyecto, usuario_id)

        items = await self.interacciones.list_by_diagrama(
            diagrama_id, skip=skip, limit=limit
        )
        return [InteraccionIAResponse.model_validate(i) for i in items]

    async def listar_por_proyecto(
        self,
        proyecto_id: int,
        *,
        usuario_id: int,
        skip: int = 0,
        limit: int = 50,
    ) -> Sequence[InteraccionIAResponse]:
        await self._require_miembro_en_proyecto(proyecto_id, usuario_id)
        items = await self.interacciones.list_by_proyecto(
            proyecto_id, skip=skip, limit=limit
        )
        return [InteraccionIAResponse.model_validate(i) for i in items]

    async def obtener_interaccion(
        self, interaccion_id: int, *, usuario_id: int
    ) -> InteraccionIAResponse:
        interaccion = await self.interacciones.get_by_id(interaccion_id)
        if interaccion is None:
            raise NotFoundError("Interacción no encontrada")

        # El usuario debe pertenecer al proyecto de la interacción
        await self._require_miembro_en_proyecto(
            interaccion.id_proyecto, usuario_id
        )
        return InteraccionIAResponse.model_validate(interaccion)

    # ==================================================================
    # PROVEEDOR IA
    # ==================================================================
    async def _invocar_proveedor_ia(
        self,
        *,
        prompt: str,
        contexto: dict[str, Any],
        canal: str,
    ) -> dict[str, Any]:
        """
        Invoca el proveedor de IA con AUTO-DETECCIÓN online/offline:

        1. NUBE  — `AI_PROVIDER != internal` + `AI_API_KEY` + internet:
           LLM vía API OpenAI-compatible (OpenAI, Gemini, Groq, GLM,
           DeepSeek, OpenRouter…). Puede devolver un DIAGRAMA COMPLETO.
        2. LOCAL — sin clave o sin internet: Ollama local (gratuito) si
           está corriendo (`AI_LOCAL_BASE_URL`).
        3. INTERNO — parser heurístico offline (siempre disponible).

        En todos los casos la respuesta se convierte en acciones propuestas
        (CREAR_CLASE_COMPLETA, CREAR_RELACION, CREAR_CLASE, AGREGAR_ATRIBUTO)
        que el cliente aplica al confirmar.
        """
        from app.ai.provider import resolver_cliente_ia

        cliente, modo, detalle = resolver_cliente_ia()
        if cliente is not None:
            try:
                logger.info("IA chat usando %s (%s)", modo, detalle)
                return await self._invocar_llm(cliente, prompt, contexto)
            except Exception as exc:
                # Registrar y caer al parser interno para no bloquear al usuario
                logger.warning(
                    "IA %s falló (%s); se usa el parser interno", modo, exc
                )

        return self._parser_interno(prompt, contexto)

    async def _invocar_llm(
        self,
        cliente: Any,
        prompt: str,
        contexto: dict[str, Any],
    ) -> dict[str, Any]:
        """Camino LLM: construye el prompt con contexto y normaliza la salida."""
        from app.ai.uml_prompts import (
            PROMPT_SISTEMA_TEXTO,
            extraer_json,
            normalizar_diagrama_ia,
        )

        # Contexto opcional enviado por el cliente: clases ya existentes
        clases_existentes: list[str] = []
        if isinstance(contexto, dict):
            existentes = contexto.get("clases_existentes") or []
            if isinstance(existentes, list):
                clases_existentes = [str(c) for c in existentes[:60]]

        user_content = prompt.strip()
        if clases_existentes:
            user_content = (
                f"Clases que ya existen en el diagrama: "
                f"{', '.join(clases_existentes)}.\n\nSolicitud: {user_content}"
            )

        contenido = await cliente.chat_json(PROMPT_SISTEMA_TEXTO, user_content)
        data = extraer_json(contenido)
        if data is None:
            raise AIServiceError(
                "La IA no devolvió un JSON válido para el prompt"
            )

        texto_respuesta = str(data.get("texto_respuesta") or "").strip()
        diagrama, advertencias = normalizar_diagrama_ia(data)
        if advertencias:
            texto_respuesta = (
                f"{texto_respuesta}\n\nNotas: " + " ".join(advertencias)
            ).strip()

        # Convertir el diagrama normalizado en acciones propuestas
        acciones = _diagrama_a_acciones(diagrama)

        if not acciones and not texto_respuesta:
            texto_respuesta = (
                "No pude interpretar la solicitud como un diagrama. "
                "Probá describiendo el sistema o las clases que necesitás."
            )

        return {
            "texto_respuesta": texto_respuesta or "Diagrama generado.",
            "acciones_propuestas": acciones,
        }

    def _parser_interno(
        self, prompt: str, contexto: dict[str, Any]
    ) -> dict[str, Any]:
        """
        Parser heurístico offline para prompts en español (modo internal).

        Reconoce órdenes concretas Y descripciones simples de sistemas:
          - "crea la clase Paciente"
          - "agrega el atributo nombre a la clase Paciente"
          - "crea las clases Alumno, Curso y Profesor"
          - "relaciona Alumno con Curso" / "Alumno hereda de Persona"
          - descripciones con clases Capitalizadas ("diagrama de ventas con
            Producto, Cliente y Venta")

        Con un proveedor LLM configurado este parser queda como fallback.
        """
        texto = prompt.strip()
        acciones: list[AccionIAPropuesta] = []

        # Dividir en oraciones para soportar varias órdenes juntas
        oraciones = [
            o.strip() for o in re.split(r"[.;\n]", texto) if o.strip()
        ]

        for oracion in oraciones:
            acciones.extend(self._acciones_de_oracion(oracion))

        # Descripción libre: "diagrama de X con A, B y C" -> clases sueltas
        if not acciones:
            acciones.extend(self._clases_desde_descripcion(texto))

        if acciones:
            respuesta = (
                "Propuesta lista. Revisá las acciones y aplicálas al diagrama."
            )
        else:
            respuesta = (
                "No pude interpretar una acción concreta en tu solicitud. "
                "Configurá un proveedor de IA (AI_PROVIDER + AI_API_KEY) para "
                "generar diagramas completos, o probá con órdenes como: "
                "'crea la clase Paciente', 'crea las clases Alumno, Curso y "
                "Profesor', 'agrega el atributo nombre a la clase Paciente' "
                "o 'relaciona Alumno con Curso'."
            )

        return {
            "texto_respuesta": respuesta,
            "acciones_propuestas": acciones,
        }

    def _acciones_de_oracion(self, oracion: str) -> list[AccionIAPropuesta]:
        """Extrae acciones estructuradas de una oración en español."""
        acciones: list[AccionIAPropuesta] = []

        # --- AGREGAR_ATRIBUTO: "agrega/el atributo X a la clase Y" ---
        m = re.search(
            r"atributo\s+([A-Za-z_][\w]*)\s+(?:a|en|de)(?:\s+la)?\s+clase\s+"
            r"([A-Za-z_][\w]*)",
            oracion,
            re.IGNORECASE,
        )
        if m:
            nombre_clase = self._pascal(m.group(2))
            nombre_attr = self._camel(m.group(1))
            acciones.append(
                AccionIAPropuesta(
                    tipo="AGREGAR_ATRIBUTO",
                    payload={
                        "clase": nombre_clase,
                        "atributo": nombre_attr,
                        "tipo_dato": "String",
                    },
                    descripcion=(
                        f"Agregar atributo {nombre_attr} "
                        f"a la clase {nombre_clase}"
                    ),
                )
            )
            return acciones

        # --- CREAR_RELACION: "relaciona X con Y", "X hereda de Y", ... ---
        m = re.search(
            r"(?:relaciona|asocia|conecta)\s+([A-Za-z_][\w]*)\s+con\s+"
            r"([A-Za-z_][\w]*)",
            oracion,
            re.IGNORECASE,
        )
        tipo_detectado = "ASOCIACION"
        if not m:
            m = re.search(
                r"([A-Za-z_][\w]*)\s+(?:hereda\s+de|extiende)\s+([A-Za-z_][\w]*)",
                oracion,
                re.IGNORECASE,
            )
            tipo_detectado = "GENERALIZACION"
        if not m:
            m = re.search(
                r"([A-Za-z_][\w]*)\s+(?:implementa)\s+([A-Za-z_][\w]*)",
                oracion,
                re.IGNORECASE,
            )
            tipo_detectado = "REALIZACION"
        if m:
            acciones.append(
                AccionIAPropuesta(
                    tipo="CREAR_RELACION",
                    payload={
                        "origen": self._pascal(m.group(1)),
                        "destino": self._pascal(m.group(2)),
                        "tipo": tipo_detectado,
                    },
                    descripcion=(
                        f"Crear relación {tipo_detectado} entre "
                        f"{self._pascal(m.group(1))} y {self._pascal(m.group(2))}"
                    ),
                )
            )
            return acciones

        # --- CREAR_CLASE (singular) ---
        m = re.search(
            r"(?:crea|crear|agrega|añade|add)\s+(?:la\s+|el\s+)?clase\s+"
            r"([A-Za-z_][\w]*)",
            oracion,
            re.IGNORECASE,
        )
        if m:
            nombre = self._pascal(m.group(1))
            acciones.append(
                AccionIAPropuesta(
                    tipo="CREAR_CLASE",
                    payload={"nombre": nombre},
                    descripcion=f"Crear la clase {nombre}",
                )
            )
            return acciones

        # --- Clases múltiples: "crea las clases A, B y C" ---
        m = re.search(
            r"clases?\s+([A-Za-z_][\w]*(?:\s*(?:,|\by\b|\be\b|\band\b)\s*[A-Za-z_][\w]*)+)",
            oracion,
            re.IGNORECASE,
        )
        if m:
            nombres = re.split(
                r"\s*(?:,|\by\b|\be\b|\band\b)\s*", m.group(1).strip()
            )
            for nombre in nombres:
                nombre = nombre.strip()
                if not nombre:
                    continue
                nombre = self._pascal(nombre)
                acciones.append(
                    AccionIAPropuesta(
                        tipo="CREAR_CLASE",
                        payload={"nombre": nombre},
                        descripcion=f"Crear la clase {nombre}",
                    )
                )
            return acciones

        return acciones

    def _clases_desde_descripcion(
        self, texto: str
    ) -> list[AccionIAPropuesta]:
        """
        Último recurso offline: extrae nombres propios Capitalizados de una
        descripción libre y los propone como clases. Es una aproximación
        simple; con LLM configurado el resultado es mucho mejor.
        """
        if not re.search(r"diagrama|sistema|clases|modelo", texto.lower()):
            return []
        candidatos = re.findall(r"\b[A-Z][a-zA-Z0-9_]{2,}\b", texto)
        excluidas = {
            "Diagrama", "Sistema", "Clase", "Clases", "Uml", "UML", "DevForge",
        }
        vistas: list[str] = []
        for c in candidatos:
            if c in excluidas or c in vistas:
                continue
            vistas.append(c)
        return [
            AccionIAPropuesta(
                tipo="CREAR_CLASE",
                payload={"nombre": nombre},
                descripcion=f"Crear la clase {nombre}",
            )
            for nombre in vistas[:8]
        ]

    @staticmethod
    def _pascal(nombre: str) -> str:
        partes = re.split(r"[\s_\-]+", nombre.strip())
        return "".join(p[0].upper() + p[1:] for p in partes if p)

    @staticmethod
    def _camel(nombre: str) -> str:
        partes = re.split(r"[\s_\-]+", nombre.strip())
        if not partes:
            return nombre
        primera = partes[0][0].lower() + partes[0][1:]
        return primera + "".join(p[0].upper() + p[1:] for p in partes[1:])

    # ==================================================================
    # HELPERS
    # ==================================================================
    async def _require_miembro_en_proyecto(
        self, proyecto_id: int, usuario_id: int
    ) -> None:
        miembro = await self.miembros.get_by_proyecto_usuario(
            proyecto_id, usuario_id
        )
        if miembro is None:
            raise NotFoundError("Recurso no encontrado")

    async def _require_editor_en_proyecto(
        self, proyecto_id: int, usuario_id: int
    ) -> None:
        miembro = await self.miembros.get_by_proyecto_usuario(
            proyecto_id, usuario_id
        )
        if miembro is None:
            raise NotFoundError("Recurso no encontrado")
        if miembro.rol_en_proyecto not in ("PROPIETARIO", "EDITOR"):
            raise ForbiddenError(
                "Se requiere rol EDITOR o PROPIETARIO en el proyecto"
            )