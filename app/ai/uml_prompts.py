# app/ai/uml_prompts.py
"""
Prompts de sistema y normalización de salida para la IA de DevForge.

Contrato JSON común (visión y texto). El modelo SIEMPRE responde con un
objeto JSON de la forma:

{
  "texto_respuesta": "breve explicación en español",
  "clases": [
    {
      "nombre": "Producto",
      "es_abstracta": false,
      "estereotipo": null,              // sin << >>
      "pos_x": 40, "pos_y": 80,         // enteros, cuadrícula de 20 px
      "atributos": [
        {"nombre": "nombre", "tipo_dato": "String", "visibilidad": "-",
         "es_estatico": false, "valor_defecto": null}
      ],
      "operaciones": [
        {"nombre": "actualizarStock", "tipo_retorno": "void",
         "visibilidad": "+", "es_estatico": false,
         "parametros": [{"nombre": "cantidad", "tipo_dato": "Integer"}]}
      ]
    }
  ],
  "relaciones": [
    {
      "origen": "Producto", "destino": "Categoria",
      "tipo": "ASOCIACION",              // ASOCIACION | AGREGACION |
                                          // COMPOSICION | DEPENDENCIA |
                                          // GENERALIZACION | REALIZACION
      "multiplicidad_origen": "*",
      "multiplicidad_destino": "1",
      "nombre_asociacion": "pertenece",
      "rol_origen": null, "rol_destino": null
    }
  ]
}

Convención DevForge para AGREGACION/COMPOSICION: el rombo se dibuja en el
extremo ORIGEN, por lo tanto `origen` es el "todo" y `destino` la parte.
Para GENERALIZACION/REALIZACION: `origen` es la clase hija/implementadora y
`destino` el padre/interfaz (la flecha apunta al destino).
"""

import json
import logging
import re
from typing import Any, Optional

logger = logging.getLogger("devforge.ai.prompts")


# ======================================================================
# Prompts de sistema
# ======================================================================
PROMPT_SISTEMA_VISION = """Eres un ingeniero de software experto en UML 2.5.1 que convierte \
imágenes de diagramas de clases en datos estructurados.

Analiza la imagen y devuelve SOLO un objeto JSON válido (sin texto fuera del JSON, \
sin markdown) con esta estructura exacta:

{"texto_respuesta": "...", "clases": [...], "relaciones": [...]}

REGLAS PARA LAS CLASES:
- Transcribe TODAS las cajas/clases que aparezcan en la imagen. No omitas ninguna.
- "nombre": el nombre EXACTO de la clase tal como aparece (respetando mayúsculas, \
acentos y tildes). NUNCA inventes nombres como "Clase1" o "Class1": si el texto no es \
legible, usa la mejor lectura posible.
- "atributos": TODOS los atributos del compartimento central, con su visibilidad \
("+" público, "-" privado, "#" protegido, "~" paquete; si no se ve símbolo usa "-"), \
su nombre EXACTO y su tipo EXACTO tal como está escrito (ej: "String", "int", "Date").
- "operaciones": TODAS las operaciones del compartimento inferior, con visibilidad, \
nombre, lista de parámetros [{"nombre": "...", "tipo_dato": "..."}] y "tipo_retorno" \
(el tipo después de los dos puntos; usa "void" si no se ve).
- "es_abstracta": true solo si el nombre aparece en cursiva o hay un {abstract}.
- "estereotipo": texto entre << >> si existe, sin los símbolos; si no hay, null.
- "pos_x"/"pos_y": posición aproximada de la esquina superior izquierda de la caja en \
una cuadrícula de 20 px, manteniendo la disposición relativa del diagrama original \
(una clase arriba-izquierda tiene pos_x/pos_y menores que una abajo-derecha).

REGLAS PARA LAS RELACIONES (una entrada por cada línea que conecte dos clases):
- "tipo": determina la notación del extremo:
  * línea sólida sin flecha → "ASOCIACION"
  * rombo HUECO ◇ → "AGREGACION"  (el "origen" es la clase donde está el rombo, el todo)
  * rombo RELLENO ◆ → "COMPOSICION" (el "origen" es la clase donde está el rombo, el todo)
  * triángulo hueco Δ → "GENERALIZACION" ("origen" = clase hija, "destino" = clase padre)
  * línea discontinua con triángulo hueco → "REALIZACION" ("origen" = implementadora, \
"destino" = interfaz)
  * línea discontinua con flecha abierta → "DEPENDENCIA" ("origen" = dependiente)
- "multiplicidad_origen"/"multiplicidad_destino": los textos exactos junto a cada \
extremo ("1", "0..1", "*", "1..*", "0..*", "2..5", etc.). Si no hay texto visible, null.
- "nombre_asociacion": la etiqueta de texto sobre la línea, si existe; si no, null.
- "rol_origen"/"rol_destino": nombres de rol junto a los extremos, si existen; si no, null.
- Si la imagen muestra una clase de asociación (tabla intermedia conectada con línea \
discontinua a una asociación entre dos clases, ej. Alumno — Curso con la clase \
Inscripcion colgando de la línea): crea la clase intermedia como clase normal con sus \
atributos, y genera UNA SOLA relación entre las dos clases participantes con las \
multiplicidades dibujadas en la asociación principal, agregando el campo \
"clase_asociacion": "<nombre de la clase intermedia>". NO crees relaciones entre los \
participantes y la clase intermedia.

Ejemplo de respuesta:
{"texto_respuesta": "Diagrama con 4 clases y 5 relaciones reconstruido.",
 "clases": [{"nombre": "Alumno", "es_abstracta": false, "estereotipo": null,
   "pos_x": 40, "pos_y": 60,
   "atributos": [{"nombre": "legajo", "tipo_dato": "int", "visibilidad": "-",
     "es_estatico": false, "valor_defecto": null}],
   "operaciones": [{"nombre": "inscribirse", "tipo_retorno": "void", "visibilidad": "+",
     "es_estatico": false, "parametros": [{"nombre": "curso", "tipo_dato": "Curso"}]}]}],
 "relaciones": [{"origen": "Alumno", "destino": "Curso", "tipo": "ASOCIACION",
   "multiplicidad_origen": "1..*", "multiplicidad_destino": "1..*",
   "nombre_asociacion": "inscribe", "rol_origen": null, "rol_destino": null}]}

Si la imagen no contiene un diagrama de clases, devuelve {"texto_respuesta": "...",
"clases": [], "relaciones": []}."""


PROMPT_SISTEMA_TEXTO = """Eres el asistente de modelado UML de DevForge AI. Tu trabajo es crear o \
modificar diagramas de clases UML 2.5.1 a partir de instrucciones en lenguaje natural \
(español).

Devuelve SOLO un objeto JSON válido (sin texto fuera del JSON, sin markdown):

{"texto_respuesta": "...", "clases": [...], "relaciones": [...]}

Estructura de una clase:
{"nombre": "Producto", "es_abstracta": false, "estereotipo": null, "pos_x": 40, "pos_y": 80,
 "atributos": [{"nombre": "precio", "tipo_dato": "float", "visibilidad": "-",
   "es_estatico": false, "valor_defecto": null}],
 "operaciones": [{"nombre": "calcularDescuento", "tipo_retorno": "float", "visibilidad": "+",
   "es_estatico": false, "parametros": [{"nombre": "porcentaje", "tipo_dato": "float"}]}]}

Estructura de una relación:
{"origen": "Producto", "destino": "Categoria", "tipo": "ASOCIACION",
 "multiplicidad_origen": "*", "multiplicidad_destino": "1",
 "nombre_asociacion": "pertenece", "rol_origen": null, "rol_destino": null,
 "clase_asociacion": null}

REGLAS:
- Si el usuario pide crear/generar/dibujar un diagrama (ej: "hacé un diagrama de un sistema \
de ventas"), devuelve el diagrama COMPLETO: todas las clases necesarias (4 a 6 si el \
dominio lo amerita) con sus atributos (3-5 por clase, con tipos) y operaciones (1-3 por \
clase, con parámetros y retorno), y TODAS las relaciones entre ellas (asociaciones con \
multiplicidades, generalizaciones, composiciones…) según el dominio descrito.
- Convención para relaciones: en AGREGACION/COMPOSICION "origen" es el todo (donde va el \
rombo) y "destino" la parte; en GENERALIZACION/REALIZACION "origen" es la hija/ \
implementadora y "destino" el padre/la interfaz.
- Para una relación de muchos a muchos con clase intermedia (tabla intermedia / clase de \
asociación, ej. Alumno M:N Curso con Inscripcion): crea la clase intermedia como clase \
normal (con sus atributos) y UNA SOLA relación entre las dos clases participantes con \
las multiplicidades reales (ej. "1..*" y "1..*") y "clase_asociacion": "Inscripcion". \
NO inventes dos relaciones pasando por la intermedia.
- Tipos de relación válidos: ASOCIACION, AGREGACION, COMPOSICION, DEPENDENCIA, \
GENERALIZACION, REALIZACION.
- Tipos de dato habituales: String, Integer, Float, Double, Boolean, Date, DateTime.
- Si el usuario pide acciones concretas (ej: "crea la clase Paciente"), también devuelve \
el resultado como clases/relaciones (en este caso una sola clase y sin relaciones).
- Si el usuario menciona clases que ya existen (lista "clases_existentes" del contexto), \
puedes referenciarlas en las relaciones SIN volver a declararlas, salvo que pida \
modificarlas; si pide modificarlas, decláralas completas otra vez.
- "pos_x"/"pos_y": reparte las clases en una cuadrícula de 20 px sin superponerlas \
(aprox. 260 px de separación horizontal, 220 vertical).
- Si la solicitud no tiene sentido para un diagrama de clases, devuelve \
{"texto_respuesta": "explicación", "clases": [], "relaciones": []}."""


# ======================================================================
# Extracción robusta de JSON
# ======================================================================
def extraer_json(texto: str) -> Optional[dict[str, Any]]:
    """
    Extrae el primer objeto JSON válido de un texto del LLM.
    Tolera cercas de código (```json ... ```) y texto alrededor.
    """
    if not texto:
        return None

    limpio = texto.strip()
    # 1) Quitar cercas de código markdown
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", limpio, re.DOTALL)
    if m:
        limpio = m.group(1)
    else:
        # 2) Buscar el objeto balanceado más externo
        inicio = limpio.find("{")
        if inicio == -1:
            return None
        profundidad = 0
        en_cadena = False
        escape = False
        for i in range(inicio, len(limpio)):
            c = limpio[i]
            if escape:
                escape = False
                continue
            if c == "\\":
                escape = True
                continue
            if c == '"':
                en_cadena = not en_cadena
                continue
            if en_cadena:
                continue
            if c == "{":
                profundidad += 1
            elif c == "}":
                profundidad -= 1
                if profundidad == 0:
                    limpio = limpio[inicio : i + 1]
                    break

    try:
        data = json.loads(limpio)
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        logger.warning("No se pudo parsear JSON del LLM: %.200s", limpio)
        return None


# ======================================================================
# Normalización de clases y relaciones
# ======================================================================
_TIPOS_RELACION = {
    "ASOCIACION": "ASOCIACION",
    "ASSOCIATION": "ASOCIACION",
    "AGREGACION": "AGREGACION",
    "AGREGACIÓN": "AGREGACION",
    "AGGREGATION": "AGREGACION",
    "AGREGATION": "AGREGACION",
    "COMPOSICION": "COMPOSICION",
    "COMPOSICIÓN": "COMPOSICION",
    "COMPOSITION": "COMPOSICION",
    "DEPENDENCIA": "DEPENDENCIA",
    "DEPENDENCY": "DEPENDENCIA",
    "DEPENDS": "DEPENDENCIA",
    "GENERALIZACION": "GENERALIZACION",
    "GENERALIZACIÓN": "GENERALIZACION",
    "GENERALIZATION": "GENERALIZACION",
    "HERENCIA": "GENERALIZACION",
    "HEREDA": "GENERALIZACION",
    "INHERITANCE": "GENERALIZACION",
    "EXTENDS": "GENERALIZACION",
    "REALIZACION": "REALIZACION",
    "REALIZACIÓN": "REALIZACION",
    "REALIZATION": "REALIZACION",
    "IMPLEMENTACION": "REALIZACION",
    "IMPLEMENTA": "REALIZACION",
    "IMPLEMENTS": "REALIZACION",
    "INTERFACE_REALIZATION": "REALIZACION",
}

_VISIBILIDADES = {"+", "-", "#", "~"}
_TIPOS_DATO = {
    "string": "String", "str": "String", "texto": "String", "varchar": "String",
    "int": "Integer", "integer": "Integer", "entero": "Integer",
    "long": "Long", "float": "Float", "double": "Double",
    "decimal": "Double", "number": "Double", "numeric": "Double",
    "boolean": "Boolean", "bool": "Boolean", "bit": "Boolean",
    "date": "Date", "fecha": "Date", "datetime": "DateTime",
    "timestamp": "DateTime", "time": "Time", "void": "void",
}


def normalizar_diagrama_ia(
    data: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    """
    Normaliza y valida la salida JSON del LLM hacia la estructura neutral
    de DevForge: {"clases": [...], "relaciones": [...]}.

    Devuelve (diagrama, advertencias). Nunca lanza por datos faltantes:
    todo lo inválido se corrige o se descarta con una advertencia.
    """
    advertencias: list[str] = []
    clases_out: list[dict[str, Any]] = []
    nombres_vistos: set[str] = set()
    nombre_lower_a_nombre: dict[str, str] = {}

    clases_raw = data.get("clases") or []
    if not isinstance(clases_raw, list):
        clases_raw = []

    # ------------------------------------------------------------------
    # 1) Clases
    # ------------------------------------------------------------------
    for i, c_raw in enumerate(clases_raw):
        if not isinstance(c_raw, dict):
            continue
        nombre = str(c_raw.get("nombre") or "").strip()
        if not nombre:
            advertencias.append(f"Clase {i + 1} sin nombre: descartada")
            continue

        # Nombre único en el diagrama
        clave = nombre.lower()
        if clave in nombres_vistos:
            advertencias.append(
                f"Clase duplicada '{nombre}': se renombró como {nombre}2"
            )
            nombre = f"{nombre}2"
            clave = nombre.lower()
        nombres_vistos.add(clave)

        # Posición: enteros en cuadrícula de 20 px, no negativos
        pos_x = _a_pos_grilla(c_raw.get("pos_x"))
        pos_y = _a_pos_grilla(c_raw.get("pos_y"))
        if pos_x is None or pos_y is None:
            pos_x, pos_y = _pos_auto(i)
        else:
            pos_x += 20 * (i % 5)   # separa clases sin posición definida
            pos_y += 20 * (i % 4)

        clase = {
            "nombre": nombre,
            "es_abstracta": bool(c_raw.get("es_abstracta", False)),
            "estereotipo": _texto_o_none(c_raw.get("estereotipo"), 50),
            "pos_x": float(pos_x),
            "pos_y": float(pos_y),
            "atributos": [],
            "operaciones": [],
        }
        nombre_lower_a_nombre[clave] = nombre

        # --- Atributos ---
        attrs_raw = c_raw.get("atributos") or []
        if not isinstance(attrs_raw, list):
            attrs_raw = []
        for j, a_raw in enumerate(attrs_raw):
            if not isinstance(a_raw, dict):
                # Admitir "nombre: Tipo" como string
                if isinstance(a_raw, str) and ":" in a_raw:
                    a_nombre, _, a_tipo = a_raw.partition(":")
                    a_raw = {"nombre": a_nombre, "tipo_dato": a_tipo}
                else:
                    continue
            a_nombre = str(a_raw.get("nombre") or "").strip()
            if not a_nombre:
                continue
            vis = str(a_raw.get("visibilidad") or "-").strip()
            if vis not in _VISIBILIDADES:
                vis = "-"
            clase["atributos"].append(
                {
                    "nombre": a_nombre,
                    "tipo_dato": _normalizar_tipo(a_raw.get("tipo_dato")),
                    "visibilidad": vis,
                    "es_estatico": bool(a_raw.get("es_estatico", False)),
                    "valor_defecto": _texto_o_none(
                        a_raw.get("valor_defecto"), 100
                    ),
                    "orden": j,
                }
            )

        # --- Operaciones ---
        ops_raw = c_raw.get("operaciones") or []
        if not isinstance(ops_raw, list):
            ops_raw = []
        for j, o_raw in enumerate(ops_raw):
            if not isinstance(o_raw, dict):
                if isinstance(o_raw, str) and "(" in o_raw:
                    o_raw = {"nombre": o_raw.split("(")[0], "parametros": []}
                else:
                    continue
            o_nombre = str(o_raw.get("nombre") or "").strip()
            if not o_nombre:
                continue
            o_nombre = o_nombre.split("(")[0].strip() or o_nombre
            vis = str(o_raw.get("visibilidad") or "+").strip()
            if vis not in _VISIBILIDADES:
                vis = "+"

            params_out: list[dict[str, Any]] = []
            params_raw = o_raw.get("parametros") or []
            if not isinstance(params_raw, list):
                params_raw = []
            for k, p_raw in enumerate(params_raw):
                if isinstance(p_raw, dict):
                    p_nombre = str(p_raw.get("nombre") or "").strip()
                    if not p_nombre:
                        continue
                    params_out.append(
                        {
                            "nombre": p_nombre,
                            "tipo_dato": _normalizar_tipo(
                                p_raw.get("tipo_dato")
                            ),
                            "orden": k,
                        }
                    )
                elif isinstance(p_raw, str) and p_raw.strip():
                    pn, _, pt = p_raw.partition(":")
                    params_out.append(
                        {
                            "nombre": pn.strip() or f"param{k + 1}",
                            "tipo_dato": _normalizar_tipo(pt),
                            "orden": k,
                        }
                    )

            clase["operaciones"].append(
                {
                    "nombre": o_nombre,
                    "tipo_retorno": _normalizar_tipo(
                        o_raw.get("tipo_retorno") or "void"
                    ),
                    "visibilidad": vis,
                    "es_estatico": bool(o_raw.get("es_estatico", False)),
                    "orden": j,
                    "parametros": params_out,
                }
            )

        clases_out.append(clase)

    # ------------------------------------------------------------------
    # 2) Relaciones
    # ------------------------------------------------------------------
    relaciones_out: list[dict[str, Any]] = []
    relaciones_vistas: set[tuple[str, str, str]] = set()

    rels_raw = data.get("relaciones") or []
    if not isinstance(rels_raw, list):
        rels_raw = []

    for r_raw in rels_raw:
        if not isinstance(r_raw, dict):
            continue
        origen = str(r_raw.get("origen") or "").strip()
        destino = str(r_raw.get("destino") or "").strip()
        if not origen or not destino:
            advertencias.append("Relación sin origen o destino: descartada")
            continue

        # Resolver nombres contra las clases normalizadas (case-insensitive)
        origen_res = _resolver_clase(origen, nombre_lower_a_nombre)
        destino_res = _resolver_clase(destino, nombre_lower_a_nombre)
        if origen_res is None or destino_res is None:
            faltante = origen if origen_res is None else destino
            advertencias.append(
                f"Relación descartada: la clase '{faltante}' no existe en el diagrama"
            )
            continue

        tipo_raw = str(r_raw.get("tipo") or "ASOCIACION").strip().upper()
        tipo = _TIPOS_RELACION.get(tipo_raw)
        if tipo is None:
            advertencias.append(
                f"Tipo de relación desconocido '{tipo_raw}' "
                f"({origen_res} → {destino_res}): se usó ASOCIACION"
            )
            tipo = "ASOCIACION"

        clave = (origen_res.lower(), destino_res.lower(), tipo)
        if clave in relaciones_vistas:
            continue
        relaciones_vistas.add(clave)

        relaciones_out.append(
            {
                "origen": origen_res,
                "destino": destino_res,
                "tipo": tipo,
                "multiplicidad_origen": _normalizar_mult(
                    r_raw.get("multiplicidad_origen")
                ),
                "multiplicidad_destino": _normalizar_mult(
                    r_raw.get("multiplicidad_destino")
                ),
                "nombre_asociacion": _texto_o_none(
                    r_raw.get("nombre_asociacion"), 100
                ),
                "rol_origen": _texto_o_none(r_raw.get("rol_origen"), 100),
                "rol_destino": _texto_o_none(r_raw.get("rol_destino"), 100),
                # Clase de asociación (tabla intermedia M:N): debe existir
                # como clase del diagrama; si no existe, se descarta.
                "clase_asociacion": _resolver_clase_asociacion(
                    r_raw.get("clase_asociacion"), nombre_lower_a_nombre
                ),
            }
        )

    return {"clases": clases_out, "relaciones": relaciones_out}, advertencias


# ======================================================================
# Helpers
# ======================================================================
def _texto_o_none(valor: Any, max_len: int) -> Optional[str]:
    if valor is None:
        return None
    s = str(valor).strip().strip('"').strip("'")
    s = re.sub(r"<<|>>|«|»", "", s).strip()  # nunca guardar << >>
    return s[:max_len] if s else None


def _normalizar_tipo(tipo: Any) -> str:
    if tipo is None:
        return "String"
    s = str(tipo).strip()
    if not s:
        return "String"
    base = s.split("[")[0].strip()
    norm = _TIPOS_DATO.get(base.lower())
    if norm:
        return norm
    # Listas/colecciones "List<Producto>" → "Producto"
    m = re.match(r"^(?:List|ArrayList|Set|Collection|Array)<\s*([^>]+)\s*>$",
                 base, re.IGNORECASE)
    if m:
        return _normalizar_tipo(m.group(1))
    return base


def _normalizar_mult(valor: Any) -> Optional[str]:
    if valor is None:
        return None
    s = str(valor).strip()
    if not s or s.lower() in ("none", "null", "n/a"):
        return None
    s = s.replace("–", "-").replace("—", "-").replace("…", "..")
    if s in ("1", "0..1", "*", "0..*", "1..*", "n", "1..n"):
        return s
    if re.match(r"^\d+\.\.\d+$", s):
        return s
    if s == "0..1" or s == "0-1":
        return "0..1"
    if s in ("0-1", "1-1"):
        return "1"
    if s in ("0-*", "0...*"):
        return "0..*"
    if s in ("1-*", "1...*"):
        return "1..*"
    # Dejar el valor tal cual si es razonablemente corto
    return s[:10]


def _a_pos_grilla(valor: Any) -> Optional[int]:
    try:
        pos = int(float(valor))
    except (TypeError, ValueError):
        return None
    pos = max(0, pos)
    return round(pos / 20) * 20


def _pos_auto(indice: int) -> tuple[int, int]:
    """Posición automática en grilla: 4 columnas."""
    col = indice % 4
    fila = indice // 4
    return (60 + col * 280, 60 + fila * 220)


def _resolver_clase(
    nombre: str, nombre_lower_a_nombre: dict[str, str]
) -> Optional[str]:
    """Resuelve un nombre de clase tolerando variantes de mayúsculas/espacios."""
    clave = nombre.strip().lower()
    if clave in nombre_lower_a_nombre:
        return nombre_lower_a_nombre[clave]
    # Sin espacios / sin guiones bajos como fallback
    compacto = re.sub(r"[\s_]+", "", clave)
    for existente, canonico in nombre_lower_a_nombre.items():
        if re.sub(r"[\s_]+", "", existente) == compacto:
            return canonico
    return None


def _resolver_clase_asociacion(
    valor: Any, nombre_lower_a_nombre: dict[str, str]
) -> Optional[str]:
    """
    Resuelve el campo `clase_asociacion` de una relación (nombre de la
    clase intermedia M:N). Devuelve None si no viene o si la clase no
    existe en el diagrama (no es un error: simplemente no aplica).
    """
    if valor is None:
        return None
    s = str(valor).strip()
    if not s or s.lower() in ("none", "null", "n/a"):
        return None
    return _resolver_clase(s, nombre_lower_a_nombre)
