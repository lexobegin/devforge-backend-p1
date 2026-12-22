# app/utils/xmi_converter.py
"""
Conversión entre diagrama de clases (ORM) y XMI/XML.

Soporta TRES formatos de importación (detección automática):

1. **Formato DevForge AI** (round-trip propio, XMI 2.5 / UML 2.5):
   - `<Class>`, `<Attribute>`, `<Operation>`, `<Association>` con
     multiplicidades y roles.
   - Tipos como atributo `type="String"`.

2. **Enterprise Architect XMI 1.1 / UML 1.3**:
   - `<XMI>` con `<XMI.content>` y `<UML:Model>` dentro.
   - Clases en `<UML:Namespace.ownedElement>`, features en
     `<UML:Classifier.feature>`, tipos vía `<UML:TaggedValue tag="type">`.
   - Relaciones: `<UML:Association>` (con agregación/composición),
     `<UML:Generalization>`, `<UML:Dependency>`, `<UML:Abstraction>`
     (realización) y clases de asociación (Association Class / tabla
     intermedia M:N) vía taggedValue `associationclass`.
   - Posiciones en `<UML:DiagramElement geometry="Left=..;Top=..">`.

3. **XMI 2.1 / 2.5.1 (UML 2.x)** — la opción "XMI 2.1" y "UML 2.5.1"
   de Enterprise Architect 15+ y otros modelos UML 2:
   - `<packagedElement xmi:type="uml:Class">`, `ownedAttribute`,
     `ownedOperation`, `ownedParameter`.
   - Asociaciones con `memberEnd`/`ownedEnd` + `lowerValue`/`upperValue`.
   - `uml:Generalization`, `uml:Dependency`, `uml:InterfaceRealization`,
     `uml:Realization` y `uml:AssociationClass`.
   - En UML 2.x el extremo con `aggregation="composite"|"shared"` tipa la
     PARTE, por lo que el "todo" (donde va el rombo) es el extremo opuesto.
     En UML 1.3 (EA XMI 1.1) es al revés: el extremo con `aggregation` es el
     "todo". DevForge almacena el "todo" como ORIGEN de la relación.

La exportación se hace en formato DevForge (`formato="devforge"`, XMI 2.5)
o en formato Enterprise Architect (`formato="ea"`, XMI 1.1 / UML 1.3).
"""

from datetime import datetime
from typing import Any, Optional
from xml.etree import ElementTree as ET

from app.core.exceptions import BadRequestError
from app.utils.validators import validar_multiplicidad


# Namespaces estándar (OMG XMI / UML) — usados por DevForge AI
XMI_NS = "http://www.omg.org/spec/XMI/20131001"
UML_NS = "http://www.omg.org/spec/UML/20131001"

ET.register_namespace("xmi", XMI_NS)
ET.register_namespace("uml", UML_NS)


# Mapeo tipo_relacion (BD) → tag XMI/UML
_TIPO_A_TAG = {
    "ASOCIACION": "Association",
    "AGREGACION": "Association",
    "COMPOSICION": "Association",
    "DEPENDENCIA": "Dependency",
    "GENERALIZACION": "Generalization",
    "REALIZACION": "InterfaceRealization",
}

# Mapeo inverso (tag → tipo_relacion BD) — formato DevForge
_TAG_A_TIPO = {
    "Association": "ASOCIACION",
    "Aggregation": "AGREGACION",
    "Composition": "COMPOSICION",
    "Dependency": "DEPENDENCIA",
    "Generalization": "GENERALIZACION",
    "InterfaceRealization": "REALIZACION",
}

# Tipos canónicos DevForge ↔ tipos EA
_DEVFORE_A_EA = {
    "String": "char",
    "Text": "text",
    "Integer": "int",
    "Long": "long",
    "Short": "short",
    "Float": "float",
    "Double": "double",
    "BigDecimal": "decimal",
    "Boolean": "boolean",
    "Date": "date",
    "DateTime": "datetime",
    "Time": "time",
    "UUID": "uuid",
    "byte[]": "blob",
}

_TIPOS_EA_A_DEVFORE = {
    "char": "String", "varchar": "String", "string": "String", "String": "String",
    "text": "Text", "Text": "Text",
    "int": "Integer", "integer": "Integer", "Integer": "Integer",
    "long": "Long", "Long": "Long",
    "short": "Short",
    "float": "Float", "Float": "Float",
    "double": "Double", "Double": "Double",
    "decimal": "BigDecimal", "BigDecimal": "BigDecimal",
    "boolean": "Boolean", "Boolean": "Boolean", "bool": "Boolean",
    "date": "Date", "Date": "Date",
    "datetime": "DateTime", "DateTime": "DateTime", "timestamp": "DateTime",
    "time": "Time", "Time": "Time",
    "uuid": "UUID", "UUID": "UUID",
    "blob": "byte[]", "byte[]": "byte[]",
}


# ======================================================================
# DIAGRAMA → XMI (punto de entrada)
# ======================================================================
def diagrama_a_xmi(diagrama: Any, formato: str = "devforge") -> str:
    """
    Serializa un Diagrama ORM a XMI.
    - formato="devforge" (default): XMI 2.5 con namespaces UML 2.5.
    - formato="ea": XMI 1.1 / UML 1.3 compatible con Enterprise Architect.
    """
    if formato.lower() == "ea":
        return _diagrama_a_xmi_ea(diagrama)
    return _diagrama_a_xmi_devforge(diagrama)


def _diagrama_a_xmi_devforge(diagrama: Any) -> str:
    """
    Serializa un Diagrama ORM (con sus clases, atributos, operaciones,
    parámetros e interfaces cargados) a un string XML en formato DevForge.
    """
    root = ET.Element(
        f"{{{XMI_NS}}}XMI",
        attrib={
            "version": "2.5.1",
            "timestamp": datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
        },
    )
    meta = ET.SubElement(
        root,
        f"{{{XMI_NS}}}Documentation",
        attrib={
            "exporter": "DevForge AI",
            "diagrama_id": str(getattr(diagrama, "id", "")),
            "diagrama_nombre": getattr(diagrama, "nombre", ""),
            "version_uml": getattr(diagrama, "version_uml", "2.5.1"),
            "numero_version": str(getattr(diagrama, "numero_version", 1)),
        },
    )
    meta.text = f"Diagrama exportado por DevForge AI: {getattr(diagrama, 'nombre', '')}"

    model = ET.SubElement(
        root,
        f"{{{UML_NS}}}Model",
        attrib={f"{{{XMI_NS}}}id": f"model_{getattr(diagrama, 'id', 0)}"},
    )

    for clase in getattr(diagrama, "clases", []) or []:
        _clase_a_xml(model, clase)
    for interfaz in getattr(diagrama, "interfaces", []) or []:
        _interfaz_a_xml(model, interfaz)
    for relacion in getattr(diagrama, "relaciones", []) or []:
        _relacion_a_xml(model, relacion)

    _indent(root)
    return ET.tostring(root, encoding="unicode", xml_declaration=False)


def _clase_a_xml(parent: ET.Element, clase: Any) -> None:
    atrs = {
        f"{{{XMI_NS}}}id": f"clase_{clase.id}",
        f"{{{XMI_NS}}}type": "uml:Class",
        "name": clase.nombre,
        "isAbstract": "true" if getattr(clase, "es_abstracta", False) else "false",
        "pos_x": str(getattr(clase, "pos_x", 0)),
        "pos_y": str(getattr(clase, "pos_y", 0)),
    }
    if getattr(clase, "estereotipo", None):
        atrs["stereotype"] = clase.estereotipo

    clase_el = ET.SubElement(parent, "Class", attrib=atrs)

    for attr in getattr(clase, "atributos", []) or []:
        ET.SubElement(
            clase_el,
            "Attribute",
            attrib={
                f"{{{XMI_NS}}}id": f"attr_{attr.id}",
                "name": attr.nombre,
                "type": attr.tipo_dato,
                "visibility": _vis_a_xmi(attr.visibilidad),
                "isStatic": "true" if getattr(attr, "es_estatico", False) else "false",
                "defaultValue": getattr(attr, "valor_defecto", "") or "",
                "order": str(getattr(attr, "orden", 0)),
            },
        )

    for op in getattr(clase, "operaciones", []) or []:
        op_el = ET.SubElement(
            clase_el,
            "Operation",
            attrib={
                f"{{{XMI_NS}}}id": f"op_{op.id}",
                "name": op.nombre,
                "returnType": getattr(op, "tipo_retorno", "void"),
                "visibility": _vis_a_xmi(op.visibilidad),
                "isStatic": "true" if getattr(op, "es_estatico", False) else "false",
                "order": str(getattr(op, "orden", 0)),
            },
        )
        for param in getattr(op, "parametros", []) or []:
            ET.SubElement(
                op_el,
                "Parameter",
                attrib={
                    "name": param.nombre,
                    "type": param.tipo_dato,
                    "order": str(getattr(param, "orden", 0)),
                },
            )


def _interfaz_a_xml(parent: ET.Element, interfaz: Any) -> None:
    iface_el = ET.SubElement(
        parent,
        "Interface",
        attrib={
            f"{{{XMI_NS}}}id": f"interfaz_{interfaz.id}",
            "name": interfaz.nombre,
            "pos_x": str(getattr(interfaz, "pos_x", 0)),
            "pos_y": str(getattr(interfaz, "pos_y", 0)),
        },
    )
    for op in getattr(interfaz, "operaciones", []) or []:
        ET.SubElement(
            iface_el,
            "Operation",
            attrib={
                f"{{{XMI_NS}}}id": f"ifop_{op.id}",
                "name": op.nombre,
                "returnType": getattr(op, "tipo_retorno", "void"),
            },
        )


def _relacion_a_xml(parent: ET.Element, relacion: Any) -> None:
    tag = _TIPO_A_TAG.get(relacion.tipo_relacion, "Association")
    atrs = {
        f"{{{XMI_NS}}}id": f"rel_{relacion.id}",
        "source": f"clase_{relacion.id_clase_origen}",
        "target": f"clase_{relacion.id_clase_destino}",
        "type": relacion.tipo_relacion,
    }
    if getattr(relacion, "multiplicidad_origen", None):
        atrs["sourceMultiplicity"] = relacion.multiplicidad_origen
    if getattr(relacion, "multiplicidad_destino", None):
        atrs["targetMultiplicity"] = relacion.multiplicidad_destino
    if getattr(relacion, "nombre_asociacion", None):
        atrs["name"] = relacion.nombre_asociacion
    if getattr(relacion, "rol_origen", None):
        atrs["sourceRole"] = relacion.rol_origen
    if getattr(relacion, "rol_destino", None):
        atrs["targetRole"] = relacion.rol_destino
    # Clase de asociación (round-trip del formato DevForge)
    if getattr(relacion, "clase_asociacion_id", None):
        atrs["associationClass"] = f"clase_{relacion.clase_asociacion_id}"

    ET.SubElement(parent, tag, attrib=atrs)


def _vis_a_xmi(vis: str) -> str:
    return {
        "+": "public",
        "-": "private",
        "#": "protected",
        "~": "package",
    }.get(vis, "private")


def _vis_desde_xmi(vis: str) -> str:
    return {
        "public": "+",
        "private": "-",
        "protected": "#",
        "package": "~",
    }.get((vis or "").lower(), "-")


def _indent(elem: ET.Element, level: int = 0) -> None:
    i = "\n" + level * "  "
    if len(elem):
        if not elem.text or not elem.text.strip():
            elem.text = i + "  "
        if not elem.tail or not elem.tail.strip():
            elem.tail = i
        for child in elem:
            _indent(child, level + 1)
        if not child.tail or not child.tail.strip():
            child.tail = i
    else:
        if level and (not elem.tail or not elem.tail.strip()):
            elem.tail = i


# ======================================================================
# XMI → ESTRUCTURA (detecta formato automáticamente)
# ======================================================================
def xmi_a_estructura(xml_str: str) -> dict[str, Any]:
    """
    Parsea un string XMI/XML y devuelve una estructura neutral:
    {
      "clases": [...],
      "interfaces": [...],
      "relaciones": [...]
    }

    Detecta automáticamente el formato:
    - DevForge AI (UML 2.5 / XMI 2.5)
    - XMI 2.1 / 2.5.1 con UML 2.x (Enterprise Architect "XMI 2.1"/"2.5.1")
    - Enterprise Architect XMI 1.1 (UML 1.3)

    Lanza `BadRequestError` si el XML es inválido o no se reconoce.
    """
    if not xml_str or not xml_str.strip():
        raise BadRequestError("El XML está vacío")

    try:
        root = ET.fromstring(xml_str)
    except ET.ParseError as exc:
        raise BadRequestError(f"XML mal formado: {exc}") from exc

    formato = _detectar_formato(root)

    if formato == "enterprise_architect":
        return _parsear_enterprise_architect(root)
    elif formato == "uml2":
        return _parsear_uml2(root)
    elif formato == "devforge":
        return _parsear_devforge(root)

    raise BadRequestError(
        "Formato XMI no reconocido. Se esperaba XMI 1.1 (Enterprise "
        "Architect), XMI 2.1/2.5.1 (UML 2.x) o XMI 2.5 (DevForge AI)."
    )


def _detectar_formato(root: ET.Element) -> str:
    """
    Detecta el formato del XMI según la estructura de la raíz.
    El orden importa: primero el formato propio, luego UML 2.x y por
    último EA 1.1.
    """
    # 1) DevForge AI: <Class> con atributos propios pos_x/pos_y
    for c in root.iter():
        if _localname(c.tag) == "Class" and "pos_x" in c.attrib:
            return "devforge"

    # 2) XMI 2.x (EA 2.1 / UML 2.5.1): elementos con xmi:type="uml:..."
    for el in root.iter():
        xmi_type = el.attrib.get("xmi:type")
        if xmi_type is None:
            for k, v in el.attrib.items():
                if k.endswith("}type"):
                    xmi_type = v
                    break
        if xmi_type and xmi_type.startswith("uml:"):
            return "uml2"

    tag_root = _localname(root.tag)

    # 3) Enterprise Architect: raíz <XMI> con <XMI.content> o <UML:Model>
    if tag_root == "XMI":
        for child in root:
            if _localname(child.tag) == "content":
                return "enterprise_architect"
        for child in root.iter():
            if _localname(child.tag) == "Model":
                return "enterprise_architect"

    # 4) Fallback: si hay un <Model> en algún lado, es EA-like
    for child in root.iter():
        if _localname(child.tag) == "Model":
            return "enterprise_architect"

    return "unknown"


# ======================================================================
# PARSER: Enterprise Architect (XMI 1.1 / UML 1.3)
# ======================================================================
def _parsear_enterprise_architect(root: ET.Element) -> dict[str, Any]:
    """
    Parser para XMI 1.1 / UML 1.3 de Enterprise Architect.

    Soporta clases, interfaces, asociaciones (con multiplicidades, roles,
    nombre y agregación/composición), generalizaciones, dependencias,
    realizaciones y clases de asociación (tabla intermedia M:N).
    """
    # Paso 1: DataType (para resolver xmi.idref de tipos)
    tipos_por_id: dict[str, str] = {}
    for el in root.iter():
        if _localname(el.tag) == "DataType":
            xmi_id = el.attrib.get("xmi.id")
            nombre = el.attrib.get("name", "")
            if xmi_id and nombre:
                tipos_por_id[xmi_id] = nombre

    # Paso 2: posiciones desde <UML:DiagramElement geometry="...">
    posiciones = _colectar_posiciones(root)

    # Paso 3: clases e interfaces
    clases: list[dict[str, Any]] = []
    interfaces: list[dict[str, Any]] = []
    id_a_nombre: dict[str, str] = {}   # xmi.id → nombre

    for el in root.iter():
        tag = _localname(el.tag)
        if tag == "Class":
            nombre = el.attrib.get("name", "").strip()
            # Ignorar clases de infraestructura de EA
            if nombre in ("EARootClass",) or not nombre:
                continue
            xmi_id = el.attrib.get("xmi.id")
            if xmi_id:
                id_a_nombre[xmi_id] = nombre

            pos = posiciones.get(xmi_id, (0.0, 0.0))
            clase = _parsear_clase_ea(el, tipos_por_id, pos)
            clases.append(clase)

        elif tag == "Interface":
            nombre = el.attrib.get("name", "").strip()
            if not nombre:
                continue
            xmi_id = el.attrib.get("xmi.id")
            if xmi_id:
                id_a_nombre[xmi_id] = nombre
            pos = posiciones.get(xmi_id, (0.0, 0.0))
            interfaz = _parsear_interfaz_ea(el, pos)
            interfaces.append(interfaz)

    # Paso 4: relaciones
    relaciones: list[dict[str, Any]] = []

    # Clase de asociación: el vínculo puede venir de los DOS lados:
    #   a) En la Association: taggedValue "associationclass" = id de la clase
    #   b) En la Class: taggedValue "associationclass" = id de la Association
    # Construimos el mapa inverso (id de Association → id de clase) desde
    # las clases para resolver el caso (b).
    asociacion_a_clase: dict[str, str] = {}
    for el in root.iter():
        if _localname(el.tag) != "Class":
            continue
        clase_id = el.attrib.get("xmi.id")
        ac_assoc_id = _tagged_value(el, "associationclass")
        if clase_id and ac_assoc_id:
            asociacion_a_clase[ac_assoc_id] = clase_id

    for el in root.iter():
        tag = _localname(el.tag)
        if tag == "Association":
            # ¿Asociación con clase intermedia (Association Class)?
            ac_id = _extraer_association_class_id(el)
            if not ac_id:
                ac_id = asociacion_a_clase.get(el.attrib.get("xmi.id") or "")
            if ac_id and ac_id in id_a_nombre:
                rels = _parsear_association_con_clase_ea(
                    el, id_a_nombre, ac_id
                )
                relaciones.extend(rels)
            else:
                rel = _parsear_association_ea(el, id_a_nombre)
                if rel is not None:
                    relaciones.append(rel)
        elif tag == "Generalization":
            rel = _parsear_generalization_ea(el, id_a_nombre)
            if rel is not None:
                relaciones.append(rel)
        elif tag == "Dependency":
            rel = _parsear_dependency_ea(el, id_a_nombre, "DEPENDENCIA")
            if rel is not None:
                relaciones.append(rel)
        elif tag == "Abstraction":
            # En EA, las realizaciones se exportan como <UML:Abstraction>
            # con taggedValue ea_type="Realization" o estereotipo "realize".
            tipo = _tipo_de_abstraccion_ea(el)
            rel = _parsear_dependency_ea(el, id_a_nombre, tipo)
            if rel is not None:
                relaciones.append(rel)
        elif tag == "InterfaceRealization":
            rel = _parsear_dependency_ea(el, id_a_nombre, "REALIZACION")
            if rel is not None:
                relaciones.append(rel)

    if not clases and not interfaces:
        raise BadRequestError(
            "El XMI de Enterprise Architect no contiene clases ni interfaces."
        )

    return {
        "clases": clases,
        "interfaces": interfaces,
        "relaciones": relaciones,
    }


def _colectar_posiciones(root: ET.Element) -> dict[str, tuple[float, float]]:
    """
    Recolecta posiciones de cualquier elemento con atributos
    `subject` + `geometry="Left=..;Top=..;Right=..;Bottom=.."`.
    Funciona tanto con <UML:DiagramElement> (EA 1.1) como con las
    extensiones de diagrama de EA 2.1.
    """
    posiciones: dict[str, tuple[float, float]] = {}
    for el in root.iter():
        subject = el.attrib.get("subject")
        geometry = el.attrib.get("geometry", "")
        if not subject or "Left=" not in geometry:
            continue
        partes = _parsear_geometry(geometry)
        if "left" in partes and "top" in partes:
            posiciones.setdefault(subject, (partes["left"], partes["top"]))
    return posiciones


def _tagged_value(el: ET.Element, tag: str) -> Optional[str]:
    """Busca <UML:TaggedValue tag="..."> en los hijos directos de `el`."""
    for child in el:
        if _localname(child.tag) != "ModelElement.taggedValue":
            continue
        for tv in child:
            if _localname(tv.tag) != "TaggedValue":
                continue
            if tv.attrib.get("tag") == tag:
                return tv.attrib.get("value") or None
    return None


def _extraer_association_class_id(assoc: ET.Element) -> Optional[str]:
    """
    Devuelve el xmi.id de la clase de asociación vinculada, si la hay.

    En EA el vínculo puede estar:
    a) En la Association: taggedValue "associationclass" = id de la clase.
    b) En la Class: taggedValue "associationclass" = id de la Association
       (en ese caso NO corresponde a este método, se resuelve aparte).
    """
    return _tagged_value(assoc, "associationclass")


def _parsear_association_con_clase_ea(
    el: ET.Element,
    id_a_nombre: dict[str, str],
    association_class_id: str,
) -> list[dict[str, Any]]:
    """
    Convierte una Association con clase intermedia de EA (relación M:N
    con Association Class, ej. Alumno — Inscripcion — Curso) en UNA
    relación del formato neutral de DevForge:

      - origen (Alumno) → destino (Curso), con las multiplicidades
        originales (ej. 1..* a 1..*), y `clase_asociacion` = Inscripcion.

    La clase intermedia se importa como clase normal (con sus
    atributos/operaciones) y queda vinculada a la relación; el lienzo la
    dibuja unida a la asociación con una línea discontinua, IGUAL que
    Enterprise Architect (Association Class, UML 2.5.1 §11.5).
    """
    ends: list[ET.Element] = []
    for child in el:
        if _localname(child.tag) != "Association.connection":
            continue
        for end in child:
            if _localname(end.tag) == "AssociationEnd":
                ends.append(end)

    if len(ends) < 2:
        return []

    origen_id = ends[0].attrib.get("type")
    destino_id = ends[1].attrib.get("type")

    origen_nombre = id_a_nombre.get(origen_id or "")
    destino_nombre = id_a_nombre.get(destino_id or "")
    intermedia_nombre = id_a_nombre.get(association_class_id)

    if not (origen_nombre and destino_nombre and intermedia_nombre):
        return []

    mult_origen = _validar_multiplicidad_segura(
        ends[0].attrib.get("multiplicity")
    )
    mult_destino = _validar_multiplicidad_segura(
        ends[1].attrib.get("multiplicity")
    )

    # Nombre de la asociación (si lo tuviera)
    nombre_asociacion = (el.attrib.get("name") or "").strip() or None

    rel = {
        "origen": origen_nombre,
        "destino": destino_nombre,
        "tipo": "ASOCIACION",
        "multiplicidad_origen": mult_origen or "1..*",
        "multiplicidad_destino": mult_destino or "1..*",
        "nombre_asociacion": nombre_asociacion,
        "rol_origen": (ends[0].attrib.get("name") or "").strip() or None,
        "rol_destino": (ends[1].attrib.get("name") or "").strip() or None,
        "clase_asociacion": intermedia_nombre,
    }
    return [rel]


def _parsear_clase_ea(
    el: ET.Element,
    tipos_por_id: dict[str, str],
    posicion: tuple[float, float],
) -> dict[str, Any]:
    """
    Convierte un <UML:Class> de EA en el formato neutral de DevForge.
    """
    atributos: list[dict[str, Any]] = []
    operaciones: list[dict[str, Any]] = []

    # Buscar <UML:Classifier.feature> dentro de la clase
    for feature in el:
        if _localname(feature.tag) != "Classifier.feature":
            continue
        for hijo in feature:
            tag = _localname(hijo.tag)
            if tag == "Attribute":
                atributos.append(_parsear_attribute_ea(hijo, tipos_por_id))
            elif tag == "Operation":
                operaciones.append(_parsear_operation_ea(hijo, tipos_por_id))

    pos_x, pos_y = posicion

    # Estereotipo: <UML:ModelElement.stereotype><UML:Stereotype name="..."/>
    estereotipo = None
    for child in el:
        if _localname(child.tag) == "ModelElement.stereotype":
            for st in child:
                if _localname(st.tag) == "Stereotype":
                    estereotipo = st.attrib.get("name") or None
    if not estereotipo:
        estereotipo = _tagged_value(el, "stereotype")

    return {
        "nombre": el.attrib.get("name", "").strip(),
        "es_abstracta": el.attrib.get("isAbstract", "false").lower() == "true",
        "estereotipo": estereotipo,
        "pos_x": pos_x,
        "pos_y": pos_y,
        "atributos": atributos,
        "operaciones": operaciones,
    }


def _parsear_attribute_ea(
    el: ET.Element,
    tipos_por_id: dict[str, str],
) -> dict[str, Any]:
    """
    Convierte un <UML:Attribute> de EA en el formato neutral.
    """
    nombre = el.attrib.get("name", "").strip()
    visibility_ea = el.attrib.get("visibility", "private")

    # Tipo: primero buscamos en <UML:TaggedValue tag="type">
    tipo = _tagged_value(el, "type")

    # Fallback: resolver por xmi.idref apuntando a un DataType
    if not tipo:
        for child in el:
            if _localname(child.tag) == "StructuralFeature.type":
                for ref in child:
                    if _localname(ref.tag) == "Classifier":
                        idref = ref.attrib.get("xmi.idref")
                        if idref and idref in tipos_por_id:
                            tipo = tipos_por_id[idref]
                            break

    if not tipo:
        tipo = "String"

    # Normalizar el tipo al vocabulario de DevForge
    tipo = _TIPOS_EA_A_DEVFORE.get(tipo, tipo or "String")

    # Orden: extraer del taggedValue "position" si existe
    orden = 0
    pos_raw = _tagged_value(el, "position")
    if pos_raw:
        try:
            orden = int(pos_raw)
        except (TypeError, ValueError):
            pass

    # Valor inicial/por defecto (opcional)
    valor_defecto = None
    for child in el:
        if _localname(child.tag) == "StructuralFeature.initialValue":
            for exp in child:
                body = exp.attrib.get("body")
                if body:
                    valor_defecto = body

    return {
        "nombre": nombre,
        "tipo_dato": tipo,
        "visibilidad": _vis_desde_ea(visibility_ea),
        "es_estatico": el.attrib.get("ownerScope", "instance") == "classifier",
        "valor_defecto": valor_defecto,
        "orden": orden,
    }


def _parsear_operation_ea(
    el: ET.Element,
    tipos_por_id: dict[str, str],
) -> dict[str, Any]:
    """
    Convierte un <UML:Operation> de EA en el formato neutral.
    """
    nombre = el.attrib.get("name", "").strip()
    visibility_ea = el.attrib.get("visibility", "public")

    # Tipo de retorno: en EA puede estar en taggedValue "type" o "returnType"
    tipo_retorno = "void"
    for child in el:
        if _localname(child.tag) == "ModelElement.taggedValue":
            for tv in child:
                if _localname(tv.tag) != "TaggedValue":
                    continue
                tag = tv.attrib.get("tag")
                if tag in ("type", "returnType", "return_type"):
                    tipo_retorno = tv.attrib.get("value", "void") or "void"
                    break

    tipo_retorno = _TIPOS_EA_A_DEVFORE.get(tipo_retorno, tipo_retorno)

    # Parámetros: <UML:Parameter> dentro de <UML:BehavioralFeature.parameter>
    parametros: list[dict[str, Any]] = []
    for child in el:
        if _localname(child.tag) != "BehavioralFeature.parameter":
            continue
        for p in child:
            if _localname(p.tag) != "Parameter":
                continue
            p_nombre = p.attrib.get("name", "").strip()
            p_kind = p.attrib.get("kind", "in")
            p_tipo = None
            for sub in p:
                if _localname(sub.tag) == "ModelElement.taggedValue":
                    for tv in sub:
                        if _localname(tv.tag) == "TaggedValue" and tv.attrib.get("tag") == "type":
                            p_tipo = tv.attrib.get("value", "String") or "String"
            if not p_tipo:
                for sub in p:
                    if _localname(sub.tag) == "Parameter.type":
                        for ref in sub:
                            idref = ref.attrib.get("xmi.idref")
                            if idref and idref in tipos_por_id:
                                p_tipo = tipos_por_id[idref]
            if p_kind == "return":
                tipo_retorno = _TIPOS_EA_A_DEVFORE.get(
                    p_tipo or "void", p_tipo or "void"
                )
                continue
            p_tipo = _TIPOS_EA_A_DEVFORE.get(p_tipo or "String", p_tipo or "String")
            parametros.append({
                "nombre": p_nombre or f"param{len(parametros) + 1}",
                "tipo_dato": p_tipo,
                "orden": len(parametros),
            })

    return {
        "nombre": nombre,
        "tipo_retorno": tipo_retorno,
        "visibilidad": _vis_desde_ea(visibility_ea),
        "es_estatico": el.attrib.get("ownerScope", "instance") == "classifier",
        "orden": 0,
        "parametros": parametros,
    }


def _parsear_interfaz_ea(
    el: ET.Element, posicion: tuple[float, float]
) -> dict[str, Any]:
    """Convierte un <UML:Interface> de EA en el formato neutral."""
    operaciones: list[dict[str, Any]] = []
    for feature in el:
        if _localname(feature.tag) != "Classifier.feature":
            continue
        for hijo in feature:
            if _localname(hijo.tag) == "Operation":
                operaciones.append({
                    "nombre": hijo.attrib.get("name", "").strip(),
                    "tipo_retorno": "void",
                })
    pos_x, pos_y = posicion
    return {
        "nombre": el.attrib.get("name", "").strip(),
        "pos_x": pos_x,
        "pos_y": pos_y,
        "operaciones": operaciones,
    }


def _parsear_association_ea(
    el: ET.Element, id_a_nombre: dict[str, str]
) -> Optional[dict[str, Any]]:
    """
    Convierte un <UML:Association> de EA en el formato neutral.

    Estructura de EA:
      <UML:Association name="...">
        <UML:Association.connection>
          <UML:AssociationEnd type="EAID_origen" multiplicity="1..*"
                              aggregation="none" name="rolOrigen"/>
          <UML:AssociationEnd type="EAID_destino" .../>
        </UML:Association.connection>
      </UML:Association>

    Convención de dirección (importante):
    - En UML 1.3 el extremo con `aggregation != none` es el extremo del
      TODO (donde se dibuja el rombo).
    - En DevForge, el TODO se guarda como ORIGEN de la relación.
    Por eso, si el rombo está en el segundo extremo, se intercambian
    origen/destino para que el rombo quede del lado correcto en el lienzo.
    """
    ends: list[ET.Element] = []
    for child in el:
        if _localname(child.tag) != "Association.connection":
            continue
        for end in child:
            if _localname(end.tag) == "AssociationEnd":
                ends.append(end)

    if len(ends) < 2:
        return None

    id_end0 = ends[0].attrib.get("type") or ""
    id_end1 = ends[1].attrib.get("type") or ""

    nombre_end0 = id_a_nombre.get(id_end0)
    nombre_end1 = id_a_nombre.get(id_end1)

    if not nombre_end0 or not nombre_end1:
        return None

    agg0 = (ends[0].attrib.get("aggregation") or "none").lower()
    agg1 = (ends[1].attrib.get("aggregation") or "none").lower()

    mult0 = _validar_multiplicidad_segura(ends[0].attrib.get("multiplicity"))
    mult1 = _validar_multiplicidad_segura(ends[1].attrib.get("multiplicity"))

    # Roles (nombre del extremo en EA)
    rol0 = (ends[0].attrib.get("name") or "").strip() or None
    rol1 = (ends[1].attrib.get("name") or "").strip() or None

    # Tipo por agregación
    tipo = "ASOCIACION"
    origen_nombre, destino_nombre = nombre_end0, nombre_end1
    mult_origen, mult_destino = mult0, mult1
    rol_origen, rol_destino = rol0, rol1

    if agg0 in ("composite", "aggregate"):
        # end0 es el TODO → origen = end0 (ya está en orden)
        tipo = "COMPOSICION" if agg0 == "composite" else "AGREGACION"
    elif agg1 in ("composite", "aggregate"):
        # end1 es el TODO → intercambiar para que el rombo quede en origen
        tipo = "COMPOSICION" if agg1 == "composite" else "AGREGACION"
        origen_nombre, destino_nombre = nombre_end1, nombre_end0
        mult_origen, mult_destino = mult1, mult0
        rol_origen, rol_destino = rol1, rol0

    # Nombre de la asociación: atributo name o taggedValue "name"
    nombre_asociacion = (el.attrib.get("name") or "").strip() or None
    if not nombre_asociacion:
        nombre_asociacion = _tagged_value(el, "name")

    return {
        "origen": origen_nombre,
        "destino": destino_nombre,
        "tipo": tipo,
        "multiplicidad_origen": mult_origen,
        "multiplicidad_destino": mult_destino,
        "nombre_asociacion": nombre_asociacion,
        "rol_origen": rol_origen,
        "rol_destino": rol_destino,
    }


def _parsear_generalization_ea(
    el: ET.Element, id_a_nombre: dict[str, str]
) -> Optional[dict[str, Any]]:
    """
    Convierte un <UML:Generalization> de EA.

    Estructura típica:
      <UML:Generalization child="EAID_hijo" parent="EAID_padre"/>
    El child HEREDA del parent. Se representa como relación con
    origen=child, destino=parent, tipo=GENERALIZACION.
    """
    child_id = el.attrib.get("child") or el.attrib.get("subtype")
    parent_id = el.attrib.get("parent") or el.attrib.get("supertype")

    origen_nombre = id_a_nombre.get(child_id or "")
    destino_nombre = id_a_nombre.get(parent_id or "")

    if not origen_nombre or not destino_nombre:
        return None

    return {
        "origen": origen_nombre,
        "destino": destino_nombre,
        "tipo": "GENERALIZACION",
        "multiplicidad_origen": None,
        "multiplicidad_destino": None,
        "nombre_asociacion": None,
        "rol_origen": None,
        "rol_destino": None,
    }


def _parsear_dependency_ea(
    el: ET.Element,
    id_a_nombre: dict[str, str],
    tipo: str,
) -> Optional[dict[str, Any]]:
    """
    Convierte <UML:Dependency> / <UML:Abstraction> /
    <UML:InterfaceRealization> de EA.

    Estructura: client="EAID_dependiente" supplier="EAID_proveedor".
    DevForge: origen=client, destino=supplier.
    """
    client_id = el.attrib.get("client") or ""
    supplier_id = el.attrib.get("supplier") or ""

    # Puede haber varios clientes/proveedores separados por espacio:
    # tomamos el primero resolvable de cada lado.
    origen_nombre = None
    for cid in client_id.split():
        nombre = id_a_nombre.get(cid)
        if nombre:
            origen_nombre = nombre
            break
    destino_nombre = None
    for sid in supplier_id.split():
        nombre = id_a_nombre.get(sid)
        if nombre:
            destino_nombre = nombre
            break

    if not origen_nombre or not destino_nombre:
        return None

    return {
        "origen": origen_nombre,
        "destino": destino_nombre,
        "tipo": tipo,
        "multiplicidad_origen": None,
        "multiplicidad_destino": None,
        "nombre_asociacion": None,
        "rol_origen": None,
        "rol_destino": None,
    }


def _tipo_de_abstraccion_ea(el: ET.Element) -> str:
    """
    Distingue si un <UML:Abstraction> de EA es una realización
    (ea_type="Realization" o estereotipo "realize") u otra abstracción
    (se trata como dependencia).
    """
    ea_tipo = (_tagged_value(el, "ea_type") or "").lower()
    if "realiz" in ea_tipo:
        return "REALIZACION"

    for child in el:
        if _localname(child.tag) == "ModelElement.stereotype":
            for st in child:
                name = (st.attrib.get("name") or "").lower()
                if "realiz" in name:
                    return "REALIZACION"
    tv = (_tagged_value(el, "stereotype") or "").lower()
    if "realiz" in tv:
        return "REALIZACION"
    return "DEPENDENCIA"


def _vis_desde_ea(vis: str) -> str:
    """EA usa: public, private, protected, package."""
    return _vis_desde_xmi(vis)


def _parsear_geometry(geometry: str) -> dict[str, float]:
    """
    Parsea 'Left=248;Top=166;Right=338;Bottom=236;' a dict numérico.
    """
    result: dict[str, float] = {}
    for parte in geometry.split(";"):
        if "=" not in parte:
            continue
        k, v = parte.split("=", 1)
        k = k.strip().lower()
        try:
            result[k] = float(v)
        except (TypeError, ValueError):
            continue
    return result


def _validar_multiplicidad_segura(valor: Optional[str]) -> Optional[str]:
    """Intenta validar; si falla, devuelve el string tal cual."""
    if valor is None:
        return None
    valor = valor.strip()
    if not valor:
        return None
    try:
        return validar_multiplicidad(valor)
    except Exception:
        return valor


# ======================================================================
# PARSER: XMI 2.1 / 2.5.1 con UML 2.x (Enterprise Architect "XMI 2.1")
# ======================================================================
def _parsear_uml2(root: ET.Element) -> dict[str, Any]:
    """
    Parser para XMI 2.1 / 2.5.1 (UML 2.x): la opción "XMI 2.1" de
    Enterprise Architect 15 y modelos UML 2 de otras herramientas.

    Estructura típica:
      <xmi:XMI xmi:version="2.1" xmlns:uml="http://schema.omg.org/spec/UML/2.0">
        <uml:Model xmi:id="...">
          <packagedElement xmi:type="uml:Class" xmi:id="..." name="Alumno">
            <ownedAttribute xmi:id="..." name="legajo" visibility="private">
              <type xmi:idref="EAID_int"/>  (o atributo type="Integer")
              <lowerValue xmi:type="uml:LiteralInteger" value="1"/>
              <upperValue xmi:type="uml:LiteralUnlimitedNatural" value="*"/>
            </ownedAttribute>
            <ownedOperation .../>
          </packagedElement>
          <packagedElement xmi:type="uml:Association" xmi:id="..." memberEnd="e1 e2">
            <ownedEnd xmi:id="e1" type="..." aggregation="composite"/>
          </packagedElement>
          <packagedElement xmi:type="uml:Generalization" general=".." specific=".."/>
          <packagedElement xmi:type="uml:Dependency" client=".." supplier=".."/>
        </uml:Model>
      </xmi:XMI>
    """
    # Mapa global xmi:id → elemento (para resolver referencias)
    por_id: dict[str, ET.Element] = {}
    for el in root.iter():
        xid = _get_xmi_id(el)
        if xid:
            por_id[xid] = el

    # Nombres por id (clases e interfaces)
    id_a_nombre: dict[str, str] = {}
    for el in root.iter():
        xmi_type = _get_xmi_type(el)
        if xmi_type in ("uml:Class", "uml:Interface", "uml:AssociationClass"):
            nombre = (el.attrib.get("name") or "").strip()
            xid = _get_xmi_id(el)
            if nombre and xid:
                id_a_nombre[xid] = nombre

    # Posiciones (si el archivo incluye información de diagrama)
    posiciones = _colectar_posiciones(root)

    clases: list[dict[str, Any]] = []
    interfaces: list[dict[str, Any]] = []
    relaciones: list[dict[str, Any]] = []
    # xmi:id de clases de asociación ya convertidas
    ids_association_class: set[str] = set()

    # ------------------------------------------------------------------
    # 1) Clases e interfaces
    # ------------------------------------------------------------------
    for el in root.iter():
        xmi_type = _get_xmi_type(el)
        xid = _get_xmi_id(el) or ""
        pos = posiciones.get(xid, (0.0, 0.0))

        if xmi_type == "uml:Class":
            clases.append(_parsear_clase_uml2(el, por_id, pos))
        elif xmi_type == "uml:Interface":
            interfaces.append(_parsear_interfaz_uml2(el, por_id, pos))
        elif xmi_type == "uml:AssociationClass":
            # Asociación con clase: importa como clase normal + UNA relación
            # entre los participantes con clase_asociacion (estilo EA)
            ids_association_class.add(xid)
            clases.append(_parsear_clase_uml2(el, por_id, pos))
            rels = _parsear_asociacion_uml2(el, por_id, id_a_nombre,
                                            es_association_class=True)
            relaciones.extend(rels)

    # ------------------------------------------------------------------
    # 2) Relaciones
    # ------------------------------------------------------------------
    for el in root.iter():
        xmi_type = _get_xmi_type(el)
        xid = _get_xmi_id(el) or ""

        if xmi_type == "uml:Association":
            # Asociación con la misma id que una clase = Association Class
            # (quirk de algunos exportadores, incluido EA)
            if xid and xid in ids_association_class:
                continue
            rels = _parsear_asociacion_uml2(el, por_id, id_a_nombre)
            relaciones.extend(rels)
        elif xmi_type == "uml:Generalization":
            rel = _parsear_generalizacion_uml2(el, id_a_nombre)
            if rel is not None:
                relaciones.append(rel)
        elif xmi_type in ("uml:Dependency",):
            rel = _parsear_dependencia_uml2(el, id_a_nombre, "DEPENDENCIA")
            if rel is not None:
                relaciones.append(rel)
        elif xmi_type in ("uml:InterfaceRealization", "uml:Realization"):
            rel = _parsear_dependencia_uml2(el, id_a_nombre, "REALIZACION")
            if rel is not None:
                relaciones.append(rel)

    if not clases and not interfaces:
        raise BadRequestError(
            "El XMI UML 2.x no contiene clases ni interfaces reconocibles."
        )

    return {
        "clases": clases,
        "interfaces": interfaces,
        "relaciones": relaciones,
    }


def _get_xmi_type(el: ET.Element) -> Optional[str]:
    """Devuelve el atributo xmi:type (en cualquier namespace)."""
    t = el.attrib.get("xmi:type")
    if t:
        return t
    for k, v in el.attrib.items():
        if k.endswith("}type"):
            return v
    return None


def _parsear_clase_uml2(
    el: ET.Element,
    por_id: dict[str, ET.Element],
    posicion: tuple[float, float],
) -> dict[str, Any]:
    """Convierte <packagedElement xmi:type="uml:Class"> en formato neutral."""
    atributos: list[dict[str, Any]] = []
    operaciones: list[dict[str, Any]] = []

    for hijo in el:
        tag = _localname(hijo.tag)
        xmi_type = _get_xmi_type(hijo)

        # ownedAttribute: atributo real SOLO si no es extremo de asociación
        # (los extremos traen el atributo association="...")
        if tag in ("ownedAttribute", "attribute") and xmi_type in (
            None, "uml:Property",
        ):
            if hijo.attrib.get("association"):
                continue  # extremo de asociación, no atributo
            atributos.append(_parsear_propiedad_uml2(hijo, por_id, len(atributos)))
        elif tag in ("ownedOperation", "operation"):
            operaciones.append(
                _parsear_operacion_uml2(hijo, por_id, len(operaciones))
            )

    estereotipo = None
    for hijo in el:
        if _localname(hijo.tag).endswith("stereotype") or _get_xmi_type(
            hijo
        ) == "uml:Stereotype":
            estereotipo = hijo.attrib.get("name") or estereotipo

    return {
        "nombre": (el.attrib.get("name") or "").strip(),
        "es_abstracta": el.attrib.get("isAbstract", "false").lower() == "true",
        "estereotipo": estereotipo,
        "pos_x": posicion[0],
        "pos_y": posicion[1],
        "atributos": atributos,
        "operaciones": operaciones,
    }


def _parsear_propiedad_uml2(
    el: ET.Element, por_id: dict[str, ET.Element], orden: int
) -> dict[str, Any]:
    """Convierte <ownedAttribute> (uml:Property) en formato neutral."""
    nombre = (el.attrib.get("name") or "").strip()
    visibilidad = _vis_desde_xmi(el.attrib.get("visibility", "private"))
    tipo = _resolver_tipo_uml2(el, por_id)
    estatico = el.attrib.get("isStatic", "false").lower() == "true"

    # Valor por defecto: <defaultValue xmi:type="uml:LiteralString" value=".."/>
    valor_defecto = None
    for hijo in el:
        if _localname(hijo.tag) in ("defaultValue", "default"):
            valor_defecto = hijo.attrib.get("value") or None

    return {
        "nombre": nombre or f"atributo{orden + 1}",
        "tipo_dato": tipo,
        "visibilidad": visibilidad,
        "es_estatico": estatico,
        "valor_defecto": valor_defecto,
        "orden": orden,
    }


def _parsear_operacion_uml2(
    el: ET.Element, por_id: dict[str, ET.Element], orden: int
) -> dict[str, Any]:
    """Convierte <ownedOperation> (uml:Operation) en formato neutral."""
    nombre = (el.attrib.get("name") or "").strip()
    visibilidad = _vis_desde_xmi(el.attrib.get("visibility", "public"))
    estatico = el.attrib.get("isStatic", "false").lower() == "true"

    tipo_retorno = "void"
    parametros: list[dict[str, Any]] = []

    for hijo in el:
        if _localname(hijo.tag) in ("ownedParameter", "ownedParameterSet"):
            p_nombre = (hijo.attrib.get("name") or "").strip()
            p_tipo = _resolver_tipo_uml2(hijo, por_id)
            p_dir = (hijo.attrib.get("direction") or "in").lower()
            if p_dir == "return":
                tipo_retorno = p_tipo
                continue
            parametros.append({
                "nombre": p_nombre or f"param{len(parametros) + 1}",
                "tipo_dato": p_tipo,
                "orden": len(parametros),
            })

    return {
        "nombre": nombre or f"operacion{orden + 1}",
        "tipo_retorno": tipo_retorno,
        "visibilidad": visibilidad,
        "es_estatico": estatico,
        "orden": orden,
        "parametros": parametros,
    }


def _parsear_interfaz_uml2(
    el: ET.Element,
    por_id: dict[str, ET.Element],
    posicion: tuple[float, float],
) -> dict[str, Any]:
    """Convierte <packagedElement xmi:type="uml:Interface"> en neutral."""
    operaciones: list[dict[str, Any]] = []
    for hijo in el:
        if _localname(hijo.tag) in ("ownedOperation", "operation"):
            operaciones.append({
                "nombre": (hijo.attrib.get("name") or "").strip(),
                "tipo_retorno": _resolver_tipo_uml2_para_retorno(hijo, por_id),
            })
    return {
        "nombre": (el.attrib.get("name") or "").strip(),
        "pos_x": posicion[0],
        "pos_y": posicion[1],
        "operaciones": operaciones,
    }


def _resolver_tipo_uml2(el: ET.Element, por_id: dict[str, ET.Element]) -> str:
    """
    Resuelve el tipo de una propiedad/parámetro UML 2:
    - atributo type="Integer"
    - hijo <type xmi:idref="EAID_int"/> → nombre del DataType/Class
    - hijo <type href="...PrimitiveTypes.xmi#String"/> → fragmento
    """
    tipo = el.attrib.get("type")
    if tipo:
        return _normalizar_tipo_uml2(tipo)

    for hijo in el:
        if _localname(hijo.tag) == "type":
            idref = None
            href = None
            for k, v in hijo.attrib.items():
                if k == "xmi:idref" or k.endswith("}idref"):
                    idref = v
                elif k == "href":
                    href = v
            if href:
                return _normalizar_tipo_uml2(href.split("#")[-1])
            if idref:
                ref = por_id.get(idref)
                if ref is not None:
                    return _normalizar_tipo_uml2(
                        ref.attrib.get("name") or "String"
                    )
    return "String"


def _resolver_tipo_uml2_para_retorno(
    el: ET.Element, por_id: dict[str, ET.Element]
) -> str:
    """Igual que _resolver_tipo_uml2 pero para operaciones de interfaz."""
    for hijo in el:
        if _localname(hijo.tag) == "ownedParameter":
            if (hijo.attrib.get("direction") or "in").lower() == "return":
                return _resolver_tipo_uml2(hijo, por_id)
    return "void"


def _normalizar_tipo_uml2(tipo: str) -> str:
    """Normaliza tipos UML 2 (String, Integer, UnlimitedNatural...) y EA."""
    base = tipo.strip()
    # href de primitivas: "...PrimitiveTypes.xmi#String" ya se recortó antes
    mapping = {
        "String": "String", "char": "String", "varchar": "String",
        "Boolean": "Boolean", "boolean": "Boolean",
        "Integer": "Integer", "int": "Integer", "UnlimitedNatural": "Integer",
        "Long": "Long", "long": "Long",
        "Real": "Double", "double": "Double", "float": "Float",
        "Float": "Float", "Number": "Double",
        "Date": "Date", "DateTime": "DateTime", "datetime": "DateTime",
        "void": "void",
    }
    return mapping.get(base, base or "String")


def _multiplicidad_uml2(el: ET.Element) -> Optional[str]:
    """
    Extrae la multiplicidad de un extremo UML 2:
    - atributo multiplicity (algunos exportadores)
    - hijos <lowerValue value=".."/> y <upperValue value=".."/>
    """
    mult_attr = el.attrib.get("multiplicity")
    if mult_attr:
        return _validar_multiplicidad_segura(mult_attr)

    lower: Optional[str] = None
    upper: Optional[str] = None
    for hijo in el:
        tag = _localname(hijo.tag)
        if tag == "lowerValue":
            lower = hijo.attrib.get("value", "1")
        elif tag == "upperValue":
            upper = hijo.attrib.get("value", "1")

    if lower is None and upper is None:
        return None

    lower = (lower or "1").strip() or "1"
    upper = (upper or "1").strip() or "1"

    if upper == "*":
        return "*" if lower in ("0", "") else f"{lower}..*"
    if lower == upper:
        return lower
    return f"{lower}..{upper}"


def _fines_asociacion_uml2(
    el: ET.Element, por_id: dict[str, ET.Element]
) -> list[ET.Element]:
    """
    Devuelve los extremos (uml:Property) de una asociación UML 2,
    resolviendo memberEnd (idrefs) y/o ownedEnd.
    """
    ends: list[ET.Element] = []

    for hijo in el:
        if _localname(hijo.tag) == "ownedEnd":
            ends.append(hijo)

    if ends:
        return ends

    member_end = el.attrib.get("memberEnd", "")
    for ref in member_end.split():
        fin = por_id.get(ref)
        if fin is not None:
            ends.append(fin)

    return ends


def _parsear_asociacion_uml2(
    el: ET.Element,
    por_id: dict[str, ET.Element],
    id_a_nombre: dict[str, str],
    *,
    es_association_class: bool = False,
) -> list[dict[str, Any]]:
    """
    Convierte <packagedElement xmi:type="uml:Association"> en relaciones.

    Convención UML 2: el extremo con aggregation="composite"|"shared" tipa
    la PARTE; el rombo se dibuja en el extremo opuesto (el TODO).
    DevForge guarda el TODO como origen → si el extremo compuesto es uno,
    el origen es el tipo del OTRO extremo.

    Si `es_association_class` (uml:AssociationClass o asociación con clase
    intermedia), la clase ya se importó aparte y aquí se genera UNA sola
    relación entre los participantes con `clase_asociacion` = nombre de
    la clase intermedia (la clase queda unida a la relación con línea
    discontinua, igual que en EA).
    """
    ends = _fines_asociacion_uml2(el, por_id)

    # Resolver nombres de los extremos
    nombres_ends: list[str] = []
    for fin in ends:
        tipo_ref = fin.attrib.get("type") or ""
        nombre = id_a_nombre.get(tipo_ref)
        if nombre is None:
            ref = por_id.get(tipo_ref)
            if ref is not None:
                nombre = (ref.attrib.get("name") or "").strip() or None
        nombres_ends.append(nombre or "")

    # Filtrar extremos sin clase reconocible (p.ej. el end hacia la AC)
    pares_validos = [
        (fin, nombre)
        for fin, nombre in zip(ends, nombres_ends)
        if nombre
    ]

    if not es_association_class:
        if len(pares_validos) < 2:
            return []
        return [_construir_relacion_uml2(pares_validos, el)]

    # --- Association Class: separar el end que apunta a la propia clase ---
    propia_id = _get_xmi_id(el) or ""
    participantes = []
    clase_intermedia = None
    for fin, nombre in pares_validos:
        tipo_ref = fin.attrib.get("type") or ""
        ref = por_id.get(tipo_ref)
        es_la_propia = tipo_ref == propia_id or (
            ref is not None and _get_xmi_type(ref) == "uml:AssociationClass"
        )
        if es_la_propia and clase_intermedia is None:
            clase_intermedia = nombre
        else:
            participantes.append((fin, nombre))

    # Fallback: la clase intermedia es una AssociationClass con el mismo id
    if clase_intermedia is None and propia_id in id_a_nombre:
        clase_intermedia = id_a_nombre[propia_id]

    if clase_intermedia is None or len(participantes) < 2:
        # No se pudo identificar la estructura; tratar como asociación común
        if len(participantes) >= 2:
            return [_construir_relacion_uml2(participantes, el)]
        return []

    # UNA relación entre los participantes, cualificada por la clase intermedia
    rel = _construir_relacion_uml2(participantes, el)
    rel["clase_asociacion"] = clase_intermedia
    return [rel]


def _construir_relacion_uml2(
    pares: list[tuple[ET.Element, str]],
    el: ET.Element,
) -> dict[str, Any]:
    """Construye la relación neutral a partir de dos extremos UML 2."""
    end0, nombre0 = pares[0]
    end1, nombre1 = pares[1]

    agg0 = (end0.attrib.get("aggregation") or "none").lower()
    agg1 = (end1.attrib.get("aggregation") or "none").lower()

    tipo = "ASOCIACION"
    origen, destino = nombre0, nombre1
    mult_origen = _multiplicidad_uml2(end0)
    mult_destino = _multiplicidad_uml2(end1)
    rol_origen = (end0.attrib.get("name") or "").strip() or None
    rol_destino = (end1.attrib.get("name") or "").strip() or None

    if agg1 in ("composite", "shared"):
        # end1 tipa la parte → end0 es el TODO → origen = end0 (ya en orden)
        tipo = "COMPOSICION" if agg1 == "composite" else "AGREGACION"
    elif agg0 in ("composite", "shared"):
        # end0 tipa la parte → end1 es el TODO → intercambiar
        tipo = "COMPOSICION" if agg0 == "composite" else "AGREGACION"
        origen, destino = nombre1, nombre0
        mult_origen, mult_destino = mult_destino, mult_origen
        rol_origen, rol_destino = rol_destino, rol_origen

    nombre_asociacion = (el.attrib.get("name") or "").strip() or None

    return {
        "origen": origen,
        "destino": destino,
        "tipo": tipo,
        "multiplicidad_origen": mult_origen,
        "multiplicidad_destino": mult_destino,
        "nombre_asociacion": nombre_asociacion,
        "rol_origen": rol_origen,
        "rol_destino": rol_destino,
    }


def _parsear_generalizacion_uml2(
    el: ET.Element, id_a_nombre: dict[str, str]
) -> Optional[dict[str, Any]]:
    """
    <packagedElement xmi:type="uml:Generalization"
                     specific="hijo" general="padre"/>
    """
    child_id = el.attrib.get("specific") or ""
    parent_id = el.attrib.get("general") or ""

    origen = id_a_nombre.get(child_id)
    destino = id_a_nombre.get(parent_id)

    if not origen or not destino:
        return None

    return {
        "origen": origen,
        "destino": destino,
        "tipo": "GENERALIZACION",
        "multiplicidad_origen": None,
        "multiplicidad_destino": None,
        "nombre_asociacion": None,
        "rol_origen": None,
        "rol_destino": None,
    }


def _parsear_dependencia_uml2(
    el: ET.Element, id_a_nombre: dict[str, str], tipo: str
) -> Optional[dict[str, Any]]:
    """
    <packagedElement xmi:type="uml:Dependency|InterfaceRealization|Realization"
                     client="origen" supplier="destino"/>
    """
    client = el.attrib.get("client") or ""
    supplier = el.attrib.get("supplier") or ""

    origen = None
    for cid in client.split():
        if cid in id_a_nombre:
            origen = id_a_nombre[cid]
            break
    destino = None
    for sid in supplier.split():
        if sid in id_a_nombre:
            destino = id_a_nombre[sid]
            break

    if not origen or not destino:
        return None

    return {
        "origen": origen,
        "destino": destino,
        "tipo": tipo,
        "multiplicidad_origen": None,
        "multiplicidad_destino": None,
        "nombre_asociacion": None,
        "rol_origen": None,
        "rol_destino": None,
    }


# ======================================================================
# PARSER: DevForge AI (UML 2.5 / XMI 2.5) — formato propio
# ======================================================================
def _parsear_devforge(root: ET.Element) -> dict[str, Any]:
    """
    Parser para el formato propio de DevForge AI.
    """
    id_a_nombre: dict[str, str] = {}
    clases: list[dict[str, Any]] = []
    interfaces: list[dict[str, Any]] = []
    relaciones: list[dict[str, Any]] = []

    for el in root.iter():
        tag = _localname(el.tag)
        if tag == "Class":
            clases.append(_parse_clase_devforge(el, id_a_nombre))
        elif tag == "Interface":
            interfaces.append(_parse_interfaz_devforge(el, id_a_nombre))

    for el in root.iter():
        tag = _localname(el.tag)
        if tag in _TAG_A_TIPO:
            rel = _parse_relacion_devforge(el, id_a_nombre)
            if rel is not None:
                relaciones.append(rel)

    if not clases and not interfaces:
        raise BadRequestError(
            "El XMI no contiene clases ni interfaces reconocibles"
        )

    return {
        "clases": clases,
        "interfaces": interfaces,
        "relaciones": relaciones,
    }


def _parse_clase_devforge(
    el: ET.Element, id_a_nombre: dict[str, str]
) -> dict[str, Any]:
    nombre = el.attrib.get("name", "").strip()
    xmi_id = _get_xmi_id(el)
    if xmi_id and nombre:
        id_a_nombre[xmi_id] = nombre

    atributos: list[dict[str, Any]] = []
    operaciones: list[dict[str, Any]] = []

    for child in list(el):
        tag = _localname(child.tag)
        if tag == "Attribute":
            atributos.append({
                "nombre": child.attrib.get("name", "").strip(),
                "tipo_dato": child.attrib.get("type", "String"),
                "visibilidad": _vis_desde_xmi(
                    child.attrib.get("visibility", "private")
                ),
                "es_estatico": child.attrib.get("isStatic", "false").lower() == "true",
                "valor_defecto": child.attrib.get("defaultValue") or None,
                "orden": _safe_int(child.attrib.get("order"), 0),
            })
        elif tag == "Operation":
            params = []
            for sub in list(child):
                if _localname(sub.tag) == "Parameter":
                    params.append({
                        "nombre": sub.attrib.get("name", "").strip(),
                        "tipo_dato": sub.attrib.get("type", "String"),
                        "orden": _safe_int(sub.attrib.get("order"), 0),
                    })
            operaciones.append({
                "nombre": child.attrib.get("name", "").strip(),
                "tipo_retorno": child.attrib.get("returnType", "void"),
                "visibilidad": _vis_desde_xmi(
                    child.attrib.get("visibility", "public")
                ),
                "es_estatico": child.attrib.get("isStatic", "false").lower() == "true",
                "orden": _safe_int(child.attrib.get("order"), 0),
                "parametros": params,
            })

    return {
        "nombre": nombre,
        "es_abstracta": el.attrib.get("isAbstract", "false").lower() == "true",
        "estereotipo": el.attrib.get("stereotype") or None,
        "pos_x": _safe_float(el.attrib.get("pos_x"), 0.0),
        "pos_y": _safe_float(el.attrib.get("pos_y"), 0.0),
        "atributos": atributos,
        "operaciones": operaciones,
    }


def _parse_interfaz_devforge(
    el: ET.Element, id_a_nombre: dict[str, str]
) -> dict[str, Any]:
    nombre = el.attrib.get("name", "").strip()
    xmi_id = _get_xmi_id(el)
    if xmi_id and nombre:
        id_a_nombre[xmi_id] = nombre

    operaciones = []
    for child in list(el):
        if _localname(child.tag) == "Operation":
            operaciones.append({
                "nombre": child.attrib.get("name", "").strip(),
                "tipo_retorno": child.attrib.get("returnType", "void"),
            })

    return {
        "nombre": nombre,
        "pos_x": _safe_float(el.attrib.get("pos_x"), 0.0),
        "pos_y": _safe_float(el.attrib.get("pos_y"), 0.0),
        "operaciones": operaciones,
    }


def _parse_relacion_devforge(
    el: ET.Element, id_a_nombre: dict[str, str]
) -> Optional[dict[str, Any]]:
    tag = _localname(el.tag)
    tipo = _TAG_A_TIPO.get(tag)
    if not tipo:
        return None

    # El atributo type="..." (DevForge) es más específico que el tag:
    # distingue AGREGACION/COMPOSICION que se exportan como <Association>.
    tipo_atributo = el.attrib.get("type")
    if tipo_atributo in _TIPO_A_TAG:
        tipo = tipo_atributo

    source = el.attrib.get("source", "")
    target = el.attrib.get("target", "")

    origen_nombre = id_a_nombre.get(source)
    destino_nombre = id_a_nombre.get(target)

    if not origen_nombre or not destino_nombre:
        return None

    mult_o = _validar_multiplicidad_segura(
        el.attrib.get("sourceMultiplicity")
    )
    mult_d = _validar_multiplicidad_segura(
        el.attrib.get("targetMultiplicity")
    )

    # Clase de asociación (referencia a clase_{id} definida en el XMI)
    ac_ref = el.attrib.get("associationClass")
    clase_asociacion = id_a_nombre.get(ac_ref) if ac_ref else None

    return {
        "origen": origen_nombre,
        "destino": destino_nombre,
        "tipo": tipo,
        "multiplicidad_origen": mult_o,
        "multiplicidad_destino": mult_d,
        "nombre_asociacion": el.attrib.get("name") or None,
        "rol_origen": el.attrib.get("sourceRole") or None,
        "rol_destino": el.attrib.get("targetRole") or None,
        "clase_asociacion": clase_asociacion,
    }


# ======================================================================
# Helpers varios
# ======================================================================
def _localname(tag: str) -> str:
    """Devuelve el nombre local del tag, ignorando el namespace."""
    return tag.split("}", 1)[1] if "}" in tag else tag


def _get_xmi_id(el: ET.Element) -> Optional[str]:
    """Busca el xmi:id en cualquier namespace (xmi:id o id)."""
    for k, v in el.attrib.items():
        if k.endswith("}id") or k == "id":
            return v
    return None


def _safe_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _safe_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


# ======================================================================
# EXPORTACIÓN: formato Enterprise Architect (XMI 1.1 / UML 1.3)
# ======================================================================
def _diagrama_a_xmi_ea(diagrama: Any) -> str:
    """
    Serializa un Diagrama ORM en formato XMI 1.1 / UML 1.3 compatible
    con Enterprise Architect (opción "Import XMI 1.1").
    """
    import uuid

    # Root
    root = ET.Element("XMI", attrib={
        "xmi.version": "1.1",
        "timestamp": datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"),
    })
    root.set("xmlns:UML", "omg.org/UML1.3")

    # Header
    header = ET.SubElement(root, "XMI.header")
    doc = ET.SubElement(header, "XMI.documentation")
    ET.SubElement(doc, "XMI.exporter").text = "DevForge AI"
    ET.SubElement(doc, "XMI.exporterVersion").text = "1.0"
    ET.SubElement(doc, "XMI.exporterID").text = str(uuid.uuid4().int)[:6]
    ET.SubElement(header, "XMI.metamodel").attrib = {
        "href": "UML.xml", "xmi.version": "1.3",
    }

    # Content
    content = ET.SubElement(root, "XMI.content")
    model = ET.SubElement(content, "UML:Model", attrib={
        "name": getattr(diagrama, "nombre", "Modelo"),
        "xmi.id": f"MX_{getattr(diagrama, 'id', 0)}",
        "isRoot": "false", "isLeaf": "false", "isAbstract": "false",
        "visibility": "public",
    })
    owned = ET.SubElement(model, "UML:Namespace.ownedElement")

    # Package (EA anida el contenido en un Package)
    package = ET.SubElement(owned, "UML:Package", attrib={
        "name": getattr(diagrama, "nombre", "diagrama"),
        "xmi.id": f"EAPK_{getattr(diagrama, 'id', 0)}",
        "isRoot": "false",
        "isLeaf": "false",
        "isAbstract": "false",
        "visibility": "public",
    })
    pkg_owned = ET.SubElement(package, "UML:Namespace.ownedElement")

    # Mapeo: id de clase → xmi.id generado
    id_a_xmi: dict[int, str] = {}
    # Elemento XML de cada clase (para post-proceso de association class)
    clase_el_por_id: dict[int, ET.Element] = {}

    # Clases e interfaces
    for clase in getattr(diagrama, "clases", []) or []:
        xmi_id = f"EAID_{clase.id}_{uuid.uuid4().hex[:8]}"
        id_a_xmi[clase.id] = xmi_id
        clase_el_por_id[clase.id] = _clase_a_xml_ea(pkg_owned, clase, xmi_id)

    for interfaz in getattr(diagrama, "interfaces", []) or []:
        xmi_id = f"EAIF_{interfaz.id}_{uuid.uuid4().hex[:8]}"
        id_a_xmi[f"if_{interfaz.id}"] = xmi_id
        _interfaz_a_xml_ea(pkg_owned, interfaz, xmi_id)

    # Relaciones
    for relacion in getattr(diagrama, "relaciones", []) or []:
        origen_key = relacion.id_clase_origen
        destino_key = relacion.id_clase_destino
        origen_xmi = id_a_xmi.get(origen_key) or id_a_xmi.get(f"if_{origen_key}")
        destino_xmi = id_a_xmi.get(destino_key) or id_a_xmi.get(f"if_{destino_key}")
        if not origen_xmi or not destino_xmi:
            continue
        # Clase de asociación (Association Class / tabla intermedia)
        clase_asoc_xmi = None
        ac_id = getattr(relacion, "clase_asociacion_id", None)
        if ac_id:
            clase_asoc_xmi = id_a_xmi.get(ac_id)
        _relacion_a_xml_ea(
            pkg_owned,
            relacion,
            origen_xmi,
            destino_xmi,
            clase_asociacion_xmi=clase_asoc_xmi,
        )

    # Clase de asociación: taggedValue en el lado de la CLASE también
    # (algunas versiones de EA leen el vínculo desde la clase, no desde
    # la asociación; escribimos ambos lados para máxima compatibilidad).
    for relacion in getattr(diagrama, "relaciones", []) or []:
        ac_id = getattr(relacion, "clase_asociacion_id", None)
        if not ac_id:
            continue
        clase_el = clase_el_por_id.get(ac_id)
        if clase_el is None:
            continue
        tv = None
        for hijo in clase_el:
            if _localname(hijo.tag) == "ModelElement.taggedValue":
                tv = hijo
                break
        if tv is None:
            tv = ET.SubElement(clase_el, "UML:ModelElement.taggedValue")
        ET.SubElement(tv, "UML:TaggedValue", attrib={
            "tag": "associationclass",
            "value": f"EAID_rel_{relacion.id}",
        })

    # Diagrama visual (posiciones) — útil para que EA lo abra con layout
    diagram = ET.SubElement(content, "UML:Diagram", attrib={
        "name": getattr(diagrama, "nombre", "diagrama"),
        "xmi.id": f"EAID_diag_{getattr(diagrama, 'id', 0)}",
        "diagramType": "ClassDiagram",
        "owner": f"EAPK_{getattr(diagrama, 'id', 0)}",
        "toolName": "DevForge AI",
    })
    diagram_element = ET.SubElement(diagram, "UML:Diagram.element")
    for clase in getattr(diagrama, "clases", []) or []:
        xmi_id = id_a_xmi.get(clase.id)
        if not xmi_id:
            continue
        left = int(clase.pos_x or 0)
        top = int(clase.pos_y or 0)
        # Tamaño estimado según contenido (mínimo 140x80)
        n_miembros = len(getattr(clase, "atributos", []) or []) + len(
            getattr(clase, "operaciones", []) or []
        )
        ancho = max(140, int(getattr(clase, "_ancho", 0) or 0) or 140)
        alto = max(80, 48 + n_miembros * 14)
        ET.SubElement(diagram_element, "UML:DiagramElement", attrib={
            "geometry": f"Left={left};Top={top};Right={left + ancho};Bottom={top + alto};",
            "subject": xmi_id,
            "seqno": str(clase.id),
        })

    # DataTypes (declarar los tipos usados)
    _declarar_datatypes_ea(pkg_owned, diagrama)

    # Indent para legibilidad
    _indent(root)
    return ET.tostring(root, encoding="unicode", xml_declaration=False)


def _clase_a_xml_ea(parent: ET.Element, clase: Any, xmi_id: str) -> ET.Element:
    """Genera un <UML:Class> en formato EA. Devuelve el elemento creado."""
    class_el = ET.SubElement(parent, "UML:Class", attrib={
        "name": clase.nombre,
        "xmi.id": xmi_id,
        "visibility": "public",
        "isRoot": "false",
        "isLeaf": "false",
        "isAbstract": "true" if clase.es_abstracta else "false",
        "isActive": "false",
    })

    if getattr(clase, "estereotipo", None):
        st = ET.SubElement(class_el, "UML:ModelElement.stereotype")
        ET.SubElement(st, "UML:Stereotype", attrib={"name": clase.estereotipo})

    if clase.atributos or clase.operaciones:
        feature = ET.SubElement(class_el, "UML:Classifier.feature")
        for attr in clase.atributos:
            attr_el = ET.SubElement(feature, "UML:Attribute", attrib={
                "name": attr.nombre,
                "visibility": _vis_a_xmi(attr.visibilidad),
                "changeable": "none",
                "ownerScope": (
                    "classifier" if getattr(attr, "es_estatico", False)
                    else "instance"
                ),
                "targetScope": "instance",
            })
            # StructuralFeature.type (referencia al DataType)
            sft = ET.SubElement(attr_el, "UML:StructuralFeature.type")
            tipo_ea = _DEVFORE_A_EA.get(attr.tipo_dato, attr.tipo_dato)
            ET.SubElement(sft, "UML:Classifier", attrib={
                "xmi.idref": f"eaxmiid_{tipo_ea}",
            })
            # TaggedValue con el tipo explícito
            tv_container = ET.SubElement(attr_el, "UML:ModelElement.taggedValue")
            ET.SubElement(tv_container, "UML:TaggedValue", attrib={
                "tag": "type", "value": tipo_ea,
            })
            ET.SubElement(tv_container, "UML:TaggedValue", attrib={
                "tag": "position", "value": str(attr.orden),
            })

        for op in clase.operaciones:
            op_el = ET.SubElement(feature, "UML:Operation", attrib={
                "name": op.nombre,
                "visibility": _vis_a_xmi(op.visibilidad),
                "ownerScope": (
                    "classifier" if getattr(op, "es_estatico", False)
                    else "instance"
                ),
            })
            # Parámetros de entrada (con su tipo como taggedValue)
            params_container = ET.SubElement(
                op_el, "UML:BehavioralFeature.parameter"
            )
            for param in getattr(op, "parametros", []) or []:
                param_el = ET.SubElement(params_container, "UML:Parameter", attrib={
                    "name": param.nombre,
                    "kind": "in",
                })
                p_tipo = _DEVFORE_A_EA.get(
                    getattr(param, "tipo_dato", "String") or "String", "String"
                )
                p_tv = ET.SubElement(param_el, "UML:ModelElement.taggedValue")
                ET.SubElement(p_tv, "UML:TaggedValue", attrib={
                    "tag": "type", "value": p_tipo,
                })
            # Tipo de retorno como taggedValue
            tv_container = ET.SubElement(op_el, "UML:ModelElement.taggedValue")
            tipo_retorno = _DEVFORE_A_EA.get(
                getattr(op, "tipo_retorno", "void") or "void", "void"
            )
            ET.SubElement(tv_container, "UML:TaggedValue", attrib={
                "tag": "returnType", "value": tipo_retorno,
            })

    return class_el


def _interfaz_a_xml_ea(parent: ET.Element, interfaz: Any, xmi_id: str) -> None:
    """Genera un <UML:Interface> en formato EA."""
    iface_el = ET.SubElement(parent, "UML:Interface", attrib={
        "name": interfaz.nombre,
        "xmi.id": xmi_id,
        "visibility": "public",
    })
    if interfaz.operaciones:
        feature = ET.SubElement(iface_el, "UML:Classifier.feature")
        for op in interfaz.operaciones:
            ET.SubElement(feature, "UML:Operation", attrib={
                "name": op.nombre,
                "visibility": "public",
            })


def _relacion_a_xml_ea(
    parent: ET.Element,
    relacion: Any,
    origen_xmi: str,
    destino_xmi: str,
    *,
    clase_asociacion_xmi: Optional[str] = None,
) -> None:
    """
    Genera la relación en formato EA:
    - ASOCIACION/AGREGACION/COMPOSICION → <UML:Association> (con
      aggregation en el extremo del TODO = origen, según UML 1.3).
    - GENERALIZACION → <UML:Generalization child destino → parent origen>.
    - DEPENDENCIA → <UML:Dependency client origen → supplier destino>.
    - REALIZACION → <UML:Abstraction client origen → supplier destino>
      con ea_type Realization.

    Si `clase_asociacion_xmi` está definido, la asociación se exporta
    como ASSOCIATION CLASS (tabla intermedia M:N): se agrega el
    taggedValue "associationclass" con el xmi.id de la clase intermedia,
    igual que hace Enterprise Architect.
    """
    tipo = relacion.tipo_relacion
    xmi_id = f"EAID_rel_{relacion.id}"

    if tipo == "GENERALIZACION":
        gen = ET.SubElement(parent, "UML:Generalization", attrib={
            "xmi.id": xmi_id,
            "visibility": "public",
            # child hereda de parent: child=origen, parent=destino
            "child": origen_xmi,
            "parent": destino_xmi,
        })
        tv = ET.SubElement(gen, "UML:ModelElement.taggedValue")
        ET.SubElement(tv, "UML:TaggedValue", attrib={
            "tag": "ea_type", "value": "Generalization",
        })
        ET.SubElement(tv, "UML:TaggedValue", attrib={
            "tag": "direction", "value": "Source -> Destination",
        })
        return

    if tipo == "DEPENDENCIA":
        dep = ET.SubElement(parent, "UML:Dependency", attrib={
            "xmi.id": xmi_id,
            "visibility": "public",
            "client": origen_xmi,
            "supplier": destino_xmi,
        })
        tv = ET.SubElement(dep, "UML:ModelElement.taggedValue")
        ET.SubElement(tv, "UML:TaggedValue", attrib={
            "tag": "ea_type", "value": "Dependency",
        })
        return

    if tipo == "REALIZACION":
        abs_el = ET.SubElement(parent, "UML:Abstraction", attrib={
            "xmi.id": xmi_id,
            "visibility": "public",
            "client": origen_xmi,
            "supplier": destino_xmi,
        })
        st = ET.SubElement(abs_el, "UML:ModelElement.stereotype")
        ET.SubElement(st, "UML:Stereotype", attrib={"name": "realize"})
        tv = ET.SubElement(abs_el, "UML:ModelElement.taggedValue")
        ET.SubElement(tv, "UML:TaggedValue", attrib={
            "tag": "ea_type", "value": "Realization",
        })
        return

    # --- Asociación / Agregación / Composición ---
    assoc = ET.SubElement(parent, "UML:Association", attrib={
        "xmi.id": xmi_id,
        "name": getattr(relacion, "nombre_asociacion", None) or "",
        "visibility": "public",
        "isRoot": "false",
        "isLeaf": "false",
        "isAbstract": "false",
    })

    tv_container = ET.SubElement(assoc, "UML:ModelElement.taggedValue")
    ET.SubElement(tv_container, "UML:TaggedValue", attrib={"tag": "ea_type", "value": "Association"})
    if clase_asociacion_xmi:
        # Association Class: vínculo de la asociación hacia su clase
        ET.SubElement(tv_container, "UML:TaggedValue", attrib={
            "tag": "associationclass", "value": clase_asociacion_xmi,
        })
    if getattr(relacion, "multiplicidad_origen", None):
        ET.SubElement(tv_container, "UML:TaggedValue", attrib={"tag": "lb", "value": relacion.multiplicidad_origen})
    if getattr(relacion, "multiplicidad_destino", None):
        ET.SubElement(tv_container, "UML:TaggedValue", attrib={"tag": "rb", "value": relacion.multiplicidad_destino})

    # Association.connection con dos AssociationEnd
    conn = ET.SubElement(assoc, "UML:Association.connection")
    agg_origen = "composite" if tipo == "COMPOSICION" else (
        "aggregate" if tipo == "AGREGACION" else "none"
    )
    end0 = ET.SubElement(conn, "UML:AssociationEnd", attrib={
        "visibility": "public",
        "multiplicity": relacion.multiplicidad_origen or "1",
        "aggregation": agg_origen,
        "isOrdered": "false",
        "targetScope": "instance",
        "changeable": "none",
        "isNavigable": "true",
        "type": origen_xmi,
    })
    if getattr(relacion, "rol_origen", None):
        end0.set("name", relacion.rol_origen)
    end1 = ET.SubElement(conn, "UML:AssociationEnd", attrib={
        "visibility": "public",
        "multiplicity": relacion.multiplicidad_destino or "1",
        "aggregation": "none",
        "isOrdered": "false",
        "targetScope": "instance",
        "changeable": "none",
        "isNavigable": "true",
        "type": destino_xmi,
    })
    if getattr(relacion, "rol_destino", None):
        end1.set("name", relacion.rol_destino)


def _declarar_datatypes_ea(parent: ET.Element, diagrama: Any) -> None:
    """Declara los <UML:DataType> para todos los tipos usados."""
    tipos_usados: set[str] = set()
    for clase in getattr(diagrama, "clases", []) or []:
        for attr in getattr(clase, "atributos", []) or []:
            tipo_ea = _DEVFORE_A_EA.get(attr.tipo_dato, attr.tipo_dato)
            tipos_usados.add(tipo_ea)
        for op in getattr(clase, "operaciones", []) or []:
            tipo_ret = _DEVFORE_A_EA.get(
                getattr(op, "tipo_retorno", "void") or "void", "void"
            )
            tipos_usados.add(tipo_ret)

    for tipo in sorted(tipos_usados):
        ET.SubElement(parent, "UML:DataType", attrib={
            "xmi.id": f"eaxmiid_{tipo}",
            "name": tipo,
            "visibility": "private",
            "isRoot": "false",
            "isLeaf": "false",
            "isAbstract": "false",
        })
