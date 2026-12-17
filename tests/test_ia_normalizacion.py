# tests/test_ia_normalizacion.py
"""
Pruebas del módulo de IA: normalización JSON → estructura DevForge,
parser interno offline y conversión a acciones.

Ejecutar: python tests/test_ia_normalizacion.py
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.ai.uml_prompts import extraer_json, normalizar_diagrama_ia  # noqa: E402
from app.services.ia_service import IAService, _diagrama_a_acciones  # noqa: E402


def test_extraer_json_tolera_markdown():
    texto = """Acá está el diagrama:

```json
{"texto_respuesta": "ok", "clases": [], "relaciones": []}
```
"""
    data = extraer_json(texto)
    assert data is not None
    assert data["texto_respuesta"] == "ok"

    # Sin cercas, con texto alrededor
    data2 = extraer_json('Respuesta: {"texto_respuesta": "hola", "clases": [], "relaciones": []} saludos')
    assert data2 is not None and data2["texto_respuesta"] == "hola"

    # JSON con llaves dentro de strings
    data3 = extraer_json('{"texto_respuesta": "usa { y }", "clases": [], "relaciones": []}')
    assert data3 is not None


def test_normalizar_diagrama_completo():
    raw = {
        "texto_respuesta": "Sistema de ventas con 4 clases",
        "clases": [
            {
                "nombre": "Producto",
                "es_abstracta": False,
                "estereotipo": "entity",
                "pos_x": 42,
                "pos_y": 61,
                "atributos": [
                    {"nombre": "nombre", "tipo_dato": "string", "visibilidad": "-"},
                    {"nombre": "precio", "tipo_dato": "double", "visibilidad": "privado"},
                    {"nombre": "stock", "tipo_dato": "List", "visibilidad": "-"},
                ],
                "operaciones": [
                    {
                        "nombre": "actualizarStock(cantidad: Integer): void",
                        "visibilidad": "+",
                        "parametros": [{"nombre": "cantidad", "tipo_dato": "Integer"}],
                    }
                ],
            },
            {
                "nombre": "Categoria",
                "atributos": [{"nombre": "descripcion"}],
                "operaciones": [],
            },
            {"nombre": "", "atributos": []},  # sin nombre → descartada
            {"nombre": "Producto", "atributos": []},  # duplicada → renombrada
        ],
        "relaciones": [
            {
                "origen": "Producto",
                "destino": "Categoria",
                "tipo": "asociacion",
                "multiplicidad_origen": "0..*",
                "multiplicidad_destino": "1",
                "nombre_asociacion": "pertenece",
            },
            {
                "origen": "Producto",
                "destino": "Factura",  # clase inexistente → descartada
                "tipo": "ASOCIACION",
            },
            {
                "origen": "Categoria",
                "destino": "Producto",
                "tipo": "herencia",  # alias → GENERALIZACION
            },
            {
                "origen": "Categoria",
                "destino": "Producto",
                "tipo": "COMPOSICION",  # duplicada con distinto tipo → ok
            },
        ],
    }

    diagrama, advertencias = normalizar_diagrama_ia(raw)

    nombres = [c["nombre"] for c in diagrama["clases"]]
    assert nombres == ["Producto", "Categoria", "Producto2"], nombres

    producto = diagrama["clases"][0]
    # posiciones normalizadas a grilla de 20
    assert producto["pos_x"] == 40 and producto["pos_y"] == 60
    # tipos normalizados
    assert producto["atributos"][0]["tipo_dato"] == "String"
    assert producto["atributos"][1]["tipo_dato"] == "Double"
    assert producto["atributos"][1]["visibilidad"] == "-"  # 'privado' → '-'
    # List<Producto> sin parámetro → String? no: "List" sin <> queda "List"
    # (el normalizador convierte "List" plano tal cual)
    # operación con firma completa entrecomillada
    assert producto["operaciones"][0]["nombre"] == "actualizarStock"
    assert producto["operaciones"][0]["tipo_retorno"] == "void"
    assert producto["operaciones"][0]["parametros"][0]["nombre"] == "cantidad"
    est = producto["estereotipo"]
    assert est == "entity"

    # Relaciones
    rels = diagrama["relaciones"]
    assert len(rels) == 3, rels  # la de Factura se descartó
    r0 = rels[0]
    assert r0["tipo"] == "ASOCIACION"
    assert r0["nombre_asociacion"] == "pertenece"
    assert r0["multiplicidad_origen"] == "0..*"
    r1 = rels[1]
    assert r1["tipo"] == "GENERALIZACION"  # alias 'herencia' normalizado
    r2 = rels[2]
    assert r2["tipo"] == "COMPOSICION"

    # Hubo advertencias (clase sin nombre, duplicada, relación descartada)
    assert len(advertencias) >= 2


def test_normalizar_defensivo():
    # Entradas rotas no deben romper
    diagrama, _ = normalizar_diagrama_ia(
        {"clases": "no-es-lista", "relaciones": None, "texto_respuesta": ""}
    )
    assert diagrama == {"clases": [], "relaciones": []}

    diagrama2, _ = normalizar_diagrama_ia(
        {
            "clases": [
                {"nombre": "A", "atributos": ["nombre: String", {"nombre": "x"}],
                 "operaciones": ["guardar()"]},
            ],
            "relaciones": ["no-dict", {"origen": "A", "destino": "A"}],
        }
    )
    clase = diagrama2["clases"][0]
    assert clase["atributos"][0]["nombre"] == "nombre"
    assert clase["atributos"][0]["tipo_dato"] == "String"
    assert clase["operaciones"][0]["nombre"] == "guardar"
    # relación A→A se mantiene (self-loop es válido en UML)
    assert len(diagrama2["relaciones"]) == 1


def test_diagrama_a_acciones():
    diagrama = {
        "clases": [
            {
                "nombre": "Cliente",
                "es_abstracta": False,
                "estereotipo": None,
                "pos_x": 40,
                "pos_y": 60,
                "atributos": [
                    {"nombre": "nombre", "tipo_dato": "String",
                     "visibilidad": "-", "es_estatico": False,
                     "valor_defecto": None, "orden": 0}
                ],
                "operaciones": [],
            },
            {
                "nombre": "Venta",
                "es_abstracta": False,
                "estereotipo": None,
                "pos_x": 300,
                "pos_y": 60,
                "atributos": [],
                "operaciones": [],
            },
        ],
        "relaciones": [
            {
                "origen": "Venta",
                "destino": "Cliente",
                "tipo": "ASOCIACION",
                "multiplicidad_origen": "*",
                "multiplicidad_destino": "1",
                "nombre_asociacion": "realiza",
                "rol_origen": None,
                "rol_destino": None,
            }
        ],
    }

    acciones = _diagrama_a_acciones(diagrama)
    tipos = [a.tipo for a in acciones]
    assert tipos == ["CREAR_CLASE_COMPLETA", "CREAR_CLASE_COMPLETA", "CREAR_RELACION"]

    crear_cliente = acciones[0]
    assert crear_cliente.payload["nombre"] == "Cliente"
    assert crear_cliente.payload["atributos"][0]["nombre"] == "nombre"

    rel = acciones[2]
    assert rel.payload["origen"] == "Venta"
    assert rel.payload["multiplicidad_origen"] == "*"


def test_parser_interno_offline():
    service = IAService.__new__(IAService)  # sin DB

    # 1) Acción concreta clásica
    r1 = service._parser_interno("crea la clase Paciente", {})
    assert r1["acciones_propuestas"][0].tipo == "CREAR_CLASE"
    assert r1["acciones_propuestas"][0].payload["nombre"] == "Paciente"

    # 2) Atributo
    r2 = service._parser_interno(
        "agrega el atributo fechaNacimiento a la clase Paciente", {}
    )
    assert r2["acciones_propuestas"][0].tipo == "AGREGAR_ATRIBUTO"
    assert r2["acciones_propuestas"][0].payload["clase"] == "Paciente"
    assert r2["acciones_propuestas"][0].payload["atributo"] == "fechaNacimiento"

    # 3) Varias clases
    r3 = service._parser_interno(
        "crea las clases Alumno, Curso y Profesor", {}
    )
    nombres = [a.payload["nombre"] for a in r3["acciones_propuestas"]]
    assert nombres == ["Alumno", "Curso", "Profesor"]

    # 4) Relación
    r4 = service._parser_interno("relaciona Alumno con Curso", {})
    assert r4["acciones_propuestas"][0].tipo == "CREAR_RELACION"
    assert r4["acciones_propuestas"][0].payload["origen"] == "Alumno"
    assert r4["acciones_propuestas"][0].payload["destino"] == "Curso"

    # 5) Herencia
    r5 = service._parser_interno("Alumno hereda de Persona", {})
    assert r5["acciones_propuestas"][0].payload["tipo"] == "GENERALIZACION"
    assert r5["acciones_propuestas"][0].payload["destino"] == "Persona"

    # 6) Varias órdenes en una sola instrucción
    r6 = service._parser_interno(
        "crea la clase Persona. crea la clase Alumno. relaciona Alumno con Persona.",
        {},
    )
    tipos = [a.tipo for a in r6["acciones_propuestas"]]
    assert tipos == ["CREAR_CLASE", "CREAR_CLASE", "CREAR_RELACION"], tipos

    # 7) Descripción libre con nombres propios
    r7 = service._parser_interno(
        "hacé un diagrama de un sistema de ventas con Producto, Cliente y Venta",
        {},
    )
    nombres = [a.payload["nombre"] for a in r7["acciones_propuestas"]]
    assert "Producto" in nombres and "Cliente" in nombres and "Venta" in nombres


def test_llm_fallback_a_interno():
    """
    Sin AI_API_KEY configurada, _invocar_proveedor_ia debe usar el parser
    interno y NO lanzar error.
    """
    from app.config import settings

    assert settings.AI_API_KEY == ""  # entorno de prueba sin clave

    service = IAService.__new__(IAService)
    resultado = asyncio.run(
        service._invocar_proveedor_ia(
            prompt="crea la clase Paciente", contexto={}, canal="TEXTO"
        )
    )
    assert resultado["acciones_propuestas"][0].tipo == "CREAR_CLASE"


if __name__ == "__main__":
    import traceback

    fallas = 0
    for fn in [
        test_extraer_json_tolera_markdown,
        test_normalizar_diagrama_completo,
        test_normalizar_defensivo,
        test_diagrama_a_acciones,
        test_parser_interno_offline,
        test_llm_fallback_a_interno,
    ]:
        try:
            fn()
            print(f"PASS  {fn.__name__}")
        except Exception:
            fallas += 1
            print(f"FAIL  {fn.__name__}")
            traceback.print_exc()
    sys.exit(1 if fallas else 0)
