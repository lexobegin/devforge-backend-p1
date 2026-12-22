# tests/test_xmi_conversion.py
"""
Pruebas del conversor XMI de DevForge con muestras sintéticas que replican
la salida de Enterprise Architect 15 (XMI 1.1 y XMI 2.1) y el formato propio.

Ejecutar:  python -m pytest tests/test_xmi_conversion.py -v
(o directamente: python tests/test_xmi_conversion.py)
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.utils.xmi_converter import (  # noqa: E402
    diagrama_a_xmi,
    xmi_a_estructura,
)


# ======================================================================
# Muestra 1: XMI 1.1 / UML 1.3 estilo Enterprise Architect 15
# ======================================================================
XMI_EA_11 = """<?xml version="1.0" encoding="windows-1252"?>
<XMI xmi.version="1.1" xmlns:UML="omg.org/UML1.3" timestamp="Wed Dec 17 10:00:00 2025">
 <XMI.header>
  <XMI.documentation>
   <XMI.exporter>Enterprise Architect</XMI.exporter>
   <XMI.exporterVersion>2.5</XMI.exporterVersion>
  </XMI.documentation>
  <XMI.metamodel href="UML.xml" xmi.version="1.3"/>
 </XMI.header>
 <XMI.content>
  <UML:Model name="EA_Model" xmi.id="MX_EAID_MODEL">
   <UML:Namespace.ownedElement>
    <UML:Package name="SistemaAcademico" xmi.id="EAPK_ROOT">
     <UML:Namespace.ownedElement>
      <UML:Class name="Alumno" xmi.id="EAID_CLASE1" visibility="public" isAbstract="false">
       <UML:Classifier.feature>
        <UML:Attribute name="legajo" visibility="private">
         <UML:StructuralFeature.type>
          <UML:Classifier xmi.idref="eaxmiid_int"/>
         </UML:StructuralFeature.type>
         <UML:ModelElement.taggedValue>
          <UML:TaggedValue tag="type" value="int"/>
          <UML:TaggedValue tag="position" value="0"/>
         </UML:ModelElement.taggedValue>
        </UML:Attribute>
        <UML:Attribute name="nombre" visibility="private">
         <UML:StructuralFeature.type>
          <UML:Classifier xmi.idref="eaxmiid_char"/>
         </UML:StructuralFeature.type>
         <UML:ModelElement.taggedValue>
          <UML:TaggedValue tag="type" value="char"/>
          <UML:TaggedValue tag="position" value="1"/>
         </UML:ModelElement.taggedValue>
        </UML:Attribute>
        <UML:Operation name="inscribirse" visibility="public">
         <UML:BehavioralFeature.parameter>
          <UML:Parameter name="curso" kind="in">
           <UML:ModelElement.taggedValue>
            <UML:TaggedValue tag="type" value="Curso"/>
           </UML:ModelElement.taggedValue>
          </UML:Parameter>
         </UML:BehavioralFeature.parameter>
         <UML:ModelElement.taggedValue>
          <UML:TaggedValue tag="type" value="void"/>
         </UML:ModelElement.taggedValue>
        </UML:Operation>
       </UML:Classifier.feature>
      </UML:Class>
      <UML:Class name="Curso" xmi.id="EAID_CLASE2" visibility="public" isAbstract="false">
       <UML:Classifier.feature>
        <UML:Attribute name="codigo" visibility="private">
         <UML:StructuralFeature.type>
          <UML:Classifier xmi.idref="eaxmiid_char"/>
         </UML:StructuralFeature.type>
         <UML:ModelElement.taggedValue>
          <UML:TaggedValue tag="type" value="char"/>
         </UML:ModelElement.taggedValue>
        </UML:Attribute>
       </UML:Classifier.feature>
      </UML:Class>
      <UML:Class name="Persona" xmi.id="EAID_CLASE3" visibility="public" isAbstract="true"/>
      <UML:Class name="Inscripcion" xmi.id="EAID_CLASEAC" visibility="public" isAbstract="false">
       <UML:Classifier.feature>
        <UML:Attribute name="fecha" visibility="private">
         <UML:StructuralFeature.type>
          <UML:Classifier xmi.idref="eaxmiid_date"/>
         </UML:StructuralFeature.type>
         <UML:ModelElement.taggedValue>
          <UML:TaggedValue tag="type" value="date"/>
         </UML:ModelElement.taggedValue>
        </UML:Attribute>
       </UML:Classifier.feature>
      </UML:Class>
      <UML:Interface name="IRepository" xmi.id="EAID_IFACE1" visibility="public">
       <UML:Classifier.feature>
        <UML:Operation name="guardar" visibility="public"/>
       </UML:Classifier.feature>
      </UML:Interface>

      <!-- Asociación simple Alumno con Curso, con multiplicidades -->
      <UML:Association xmi.id="EAID_ASOC1" visibility="public">
       <UML:ModelElement.taggedValue>
        <UML:TaggedValue tag="ea_type" value="Association"/>
        <UML:TaggedValue tag="direction" value="Source -> Destination"/>
       </UML:ModelElement.taggedValue>
       <UML:Association.connection>
        <UML:AssociationEnd visibility="public" aggregation="none" isOrdered="false" isNavigable="true" type="EAID_CLASE1" multiplicity="1..*" name="inscribeA"/>
        <UML:AssociationEnd visibility="public" aggregation="none" isOrdered="false" isNavigable="true" type="EAID_CLASE2" multiplicity="1..*" name="estaEn"/>
       </UML:Association.connection>
      </UML:Association>

      <!-- Asociación con clase intermedia (Association Class / tabla M:N):
           Alumno conectado con Inscripcion conectado con Curso, con el
           taggedValue associationclass -->
      <UML:Association xmi.id="EAID_ASOC2" name="con_inscripcion" visibility="public">
       <UML:ModelElement.taggedValue>
        <UML:TaggedValue tag="ea_type" value="Association"/>
        <UML:TaggedValue tag="associationclass" value="EAID_CLASEAC"/>
       </UML:ModelElement.taggedValue>
       <UML:Association.connection>
        <UML:AssociationEnd visibility="public" aggregation="none" isNavigable="true" type="EAID_CLASE1" multiplicity="1..*"/>
        <UML:AssociationEnd visibility="public" aggregation="none" isNavigable="true" type="EAID_CLASE2" multiplicity="0..*"/>
       </UML:Association.connection>
      </UML:Association>

      <!-- Composición con el rombo en el SEGUNDO extremo (destino=todo):
           Parte EAID_CLASE1? no: CarreraPosee... usamos Curso(composite) y Tema -->
      <UML:Class name="Tema" xmi.id="EAID_CLASE4" visibility="public"/>
      <UML:Association xmi.id="EAID_ASOC3" visibility="public">
       <UML:ModelElement.taggedValue>
        <UML:TaggedValue tag="ea_type" value="Composition"/>
       </UML:ModelElement.taggedValue>
       <UML:Association.connection>
        <UML:AssociationEnd visibility="public" aggregation="none" isNavigable="true" type="EAID_CLASE4" multiplicity="0..*"/>
        <UML:AssociationEnd visibility="public" aggregation="composite" isNavigable="true" type="EAID_CLASE2" multiplicity="1"/>
       </UML:Association.connection>
      </UML:Association>

      <!-- Generalización: Alumno hereda de Persona -->
      <UML:Generalization xmi.id="EAID_GEN1" child="EAID_CLASE1" parent="EAID_CLASE3" visibility="public"/>

      <!-- Dependencia: Curso depende de Tema -->
      <UML:Dependency xmi.id="EAID_DEP1" client="EAID_CLASE2" supplier="EAID_CLASE4" visibility="public"/>

      <!-- Realización: Curso realiza IRepository -->
      <UML:Abstraction xmi.id="EAID_REAL1" client="EAID_CLASE2" supplier="EAID_IFACE1" visibility="public">
       <UML:ModelElement.stereotype>
        <UML:Stereotype name="realize"/>
       </UML:ModelElement.stereotype>
       <UML:ModelElement.taggedValue>
        <UML:TaggedValue tag="ea_type" value="Realization"/>
       </UML:ModelElement.taggedValue>
      </UML:Abstraction>
     </UML:Namespace.ownedElement>
    </UML:Package>
   </UML:Namespace.ownedElement>
  </UML:Model>

  <UML:Diagram name="DiagramaPrincipal" xmi.id="EAID_DIAG1" diagramType="ClassDiagram" toolName="Enterprise Architect 15">
   <UML:Diagram.element>
    <UML:DiagramElement geometry="Left=40;Top=60;Right=180;Bottom=160;" subject="EAID_CLASE1" seqno="1"/>
    <UML:DiagramElement geometry="Left=320;Top=60;Right=440;Bottom=140;" subject="EAID_CLASE2" seqno="2"/>
    <UML:DiagramElement geometry="Left=40;Top=280;Right=160;Bottom=350;" subject="EAID_CLASE3" seqno="3"/>
    <UML:DiagramElement geometry="Left=320;Top=280;Right=430;Bottom=350;" subject="EAID_CLASEAC" seqno="4"/>
   </UML:Diagram.element>
  </UML:Diagram>
 </XMI.content>
</XMI>
"""


def test_ea11_import_completo():
    estructura = xmi_a_estructura(XMI_EA_11)

    nombres = sorted(c["nombre"] for c in estructura["clases"])
    assert nombres == ["Alumno", "Curso", "Inscripcion", "Persona", "Tema"], nombres

    por_nombre = {c["nombre"]: c for c in estructura["clases"]}

    # --- Clase Alumno con atributos y operación ---
    alumno = por_nombre["Alumno"]
    assert alumno["pos_x"] == 40.0 and alumno["pos_y"] == 60.0
    assert len(alumno["atributos"]) == 2
    attr = alumno["atributos"][0]
    assert attr["nombre"] == "legajo"
    assert attr["tipo_dato"] == "Integer"  # int normalizado
    assert attr["visibilidad"] == "-"
    assert len(alumno["operaciones"]) == 1
    op = alumno["operaciones"][0]
    assert op["nombre"] == "inscribirse"
    assert op["tipo_retorno"] == "void"
    assert op["parametros"][0]["nombre"] == "curso"
    assert op["parametros"][0]["tipo_dato"] == "Curso"

    # --- Persona abstracta ---
    assert por_nombre["Persona"]["es_abstracta"] is True

    # --- Interfaz ---
    assert len(estructura["interfaces"]) == 1
    assert estructura["interfaces"][0]["nombre"] == "IRepository"

    # --- Relaciones ---
    tipos = {}
    for r in estructura["relaciones"]:
        tipos.setdefault(r["tipo"], []).append(r)

    # 1) Asociación simple
    asoc = tipos["ASOCIACION"]
    asoc1 = next(
        r for r in asoc if r["origen"] == "Alumno" and r["destino"] == "Curso"
        and r.get("rol_origen") == "inscribeA"
    ) if any(r.get("rol_origen") == "inscribeA" for r in asoc) else None
    # La asociación EAID_ASOC1 debe conservar Alumno→Curso con roles y mults
    asoc_simple = [
        r for r in asoc
        if r.get("rol_origen") == "inscribeA" or (
            r["origen"] == "Alumno" and r["destino"] == "Curso"
            and r.get("multiplicidad_origen") == "1..*"
            and r.get("multiplicidad_destino") == "1..*"
        )
    ]
    assert asoc_simple, f"asociación simple no encontrada: {asoc}"
    rel = asoc_simple[0]
    assert rel["multiplicidad_origen"] == "1..*"
    assert rel["multiplicidad_destino"] == "1..*"

    # 2) Clase de asociación (tabla intermedia M:N): UNA sola relación
    #    Alumno—Curso con las multiplicidades de la asociación principal y
    #    `clase_asociacion` = Inscripcion (igual que dibuja EA: la clase
    #    intermedia cuelga de la asociación con línea discontinua).
    ac = [
        r for r in asoc
        if r.get("clase_asociacion") == "Inscripcion"
    ]
    assert ac, f"clase de asociación no interpretada: {asoc}"
    assert {ac[0]["origen"], ac[0]["destino"]} == {"Alumno", "Curso"}
    assert ac[0]["multiplicidad_origen"] == "1..*"
    assert ac[0]["multiplicidad_destino"] == "0..*"
    # No debe generarse el par Alumno→Inscripcion→Curso (dos relaciones)
    assert not [
        r for r in asoc
        if r["destino"] == "Inscripcion" or r["origen"] == "Inscripcion"
    ], "la clase intermedia no debe quedar conectada con 2 relaciones"

    # 3) Composición: el rombo estaba en el SEGUNDO extremo (Curso=todo)
    #    → DevForge debe dejar origen=Curso (todo), destino=Tema (parte)
    comp = tipos["COMPOSICION"]
    comp1 = comp[0]
    assert comp1["origen"] == "Curso" and comp1["destino"] == "Tema", comp1
    assert comp1["multiplicidad_origen"] == "1"
    assert comp1["multiplicidad_destino"] == "0..*"

    # 4) Generalización: hijo=origen, padre=destino
    gen = tipos["GENERALIZACION"][0]
    assert gen["origen"] == "Alumno" and gen["destino"] == "Persona"

    # 5) Dependencia
    dep = tipos["DEPENDENCIA"][0]
    assert dep["origen"] == "Curso" and dep["destino"] == "Tema"

    # 6) Realización
    real = tipos["REALIZACION"][0]
    assert real["origen"] == "Curso" and real["destino"] == "IRepository"


# ======================================================================
# Muestra 2: XMI 2.1 / UML 2.x (opción "XMI 2.1" de EA 15)
# ======================================================================
XMI_UML21 = """<?xml version="1.0" encoding="utf-8"?>
<xmi:XMI xmi:version="2.1" xmlns:uml="http://schema.omg.org/spec/UML/2.0"
         xmlns:xmi="http://schema.omg.org/spec/XMI/2.1">
 <uml:Model xmi:id="eaxmiid0" name="EA_Model">
  <packagedElement xmi:type="uml:Package" xmi:id="eaxmiid1" name="Ventas">
   <packagedElement xmi:type="uml:Class" xmi:id="EAID_1" name="Cliente">
    <ownedAttribute xmi:id="EAID_1a" name="nombre" visibility="private">
     <type xmi:idref="EAID_TString"/>
     <lowerValue xmi:type="uml:LiteralInteger" xmi:id="EAID_1a1" value="1"/>
     <upperValue xmi:type="uml:LiteralUnlimitedNatural" xmi:id="EAID_1a2" value="1"/>
    </ownedAttribute>
    <ownedOperation xmi:id="EAID_1o" name="registrarse" visibility="public">
     <ownedParameter xmi:id="EAID_1o1" direction="return">
      <type xmi:idref="EAID_TBoolean"/>
     </ownedParameter>
    </ownedOperation>
   </packagedElement>
   <packagedElement xmi:type="uml:Class" xmi:id="EAID_2" name="Pedido" isAbstract="false">
    <ownedAttribute xmi:id="EAID_2a" name="fecha" visibility="private">
     <type xmi:idref="EAID_TDate"/>
    </ownedAttribute>
   </packagedElement>
   <packagedElement xmi:type="uml:Class" xmi:id="EAID_3" name="Producto">
    <ownedAttribute xmi:id="EAID_3a" name="precio" visibility="private">
     <type xmi:idref="EAID_TDouble"/>
    </ownedAttribute>
   </packagedElement>
   <packagedElement xmi:type="uml:AssociationClass" xmi:id="EAID_4" name="LineaPedido"
                    memberEnd="EAID_L1 EAID_L2">
    <ownedAttribute xmi:id="EAID_4a" name="cantidad" visibility="private">
     <type xmi:idref="EAID_TInteger"/>
    </ownedAttribute>
    <ownedEnd xmi:id="EAID_L1" type="EAID_2" association="EAID_4" aggregation="none"/>
    <ownedEnd xmi:id="EAID_L2" type="EAID_3" association="EAID_4" aggregation="none"/>
   </packagedElement>

   <!-- Asociación Cliente(1) con Pedido(0..*) y composición
        Pedido (todo) con LineaPedido: el extremo compuesto tipa la
        PARTE según la convención de UML 2.x -->
   <packagedElement xmi:type="uml:Association" xmi:id="EAID_A1" name="realiza">
    <memberEnd xmi:idref="EAID_E1"/>
    <memberEnd xmi:idref="EAID_E2"/>
    <ownedEnd xmi:id="EAID_E1" type="EAID_2" association="EAID_A1" aggregation="none">
     <lowerValue xmi:type="uml:LiteralInteger" xmi:id="EAID_E1l" value="0"/>
     <upperValue xmi:type="uml:LiteralUnlimitedNatural" xmi:id="EAID_E1u" value="*"/>
    </ownedEnd>
    <ownedEnd xmi:id="EAID_E2" type="EAID_1" association="EAID_A1" aggregation="none">
     <lowerValue xmi:type="uml:LiteralInteger" xmi:id="EAID_E2l" value="1"/>
     <upperValue xmi:type="uml:LiteralInteger" xmi:id="EAID_E2u" value="1"/>
    </ownedEnd>
   </packagedElement>

   <!-- Composición: Pedido (todo) con Detalle (parte)
        El extremo compuesto TIPA la parte según UML 2.x -->
   <packagedElement xmi:type="uml:Association" xmi:id="EAID_A2">
    <ownedEnd xmi:id="EAID_E3" type="EAID_2" association="EAID_A2" aggregation="none">
     <lowerValue xmi:type="uml:LiteralInteger" xmi:id="EAID_E3l" value="1"/>
     <upperValue xmi:type="uml:LiteralInteger" xmi:id="EAID_E3u" value="1"/>
    </ownedEnd>
    <ownedEnd xmi:id="EAID_E4" type="EAID_3" association="EAID_A2" aggregation="composite">
     <lowerValue xmi:type="uml:LiteralInteger" xmi:id="EAID_E4l" value="1"/>
     <upperValue xmi:type="uml:LiteralUnlimitedNatural" xmi:id="EAID_E4u" value="*"/>
    </ownedEnd>
   </packagedElement>

   <packagedElement xmi:type="uml:Generalization" xmi:id="EAID_G1"
                    specific="EAID_2" general="EAID_1"/>
   <packagedElement xmi:type="uml:Dependency" xmi:id="EAID_D1"
                    client="EAID_2" supplier="EAID_3"/>
   <!-- Tipos primitivos declarados (igual que hace EA) -->
   <packagedElement xmi:type="uml:DataType" xmi:id="EAID_TString" name="String"/>
   <packagedElement xmi:type="uml:DataType" xmi:id="EAID_TBoolean" name="Boolean"/>
   <packagedElement xmi:type="uml:DataType" xmi:id="EAID_TDate" name="Date"/>
   <packagedElement xmi:type="uml:DataType" xmi:id="EAID_TDouble" name="Double"/>
   <packagedElement xmi:type="uml:DataType" xmi:id="EAID_TInteger" name="Integer"/>
  </packagedElement>
 </uml:Model>
</xmi:XMI>
"""


def test_uml21_import():
    estructura = xmi_a_estructura(XMI_UML21)

    nombres = sorted(c["nombre"] for c in estructura["clases"])
    assert nombres == ["Cliente", "LineaPedido", "Pedido", "Producto"], nombres

    cliente = next(c for c in estructura["clases"] if c["nombre"] == "Cliente")
    assert cliente["atributos"][0]["nombre"] == "nombre"
    assert cliente["operaciones"][0]["nombre"] == "registrarse"
    assert cliente["operaciones"][0]["tipo_retorno"] == "Boolean"

    relaciones = estructura["relaciones"]

    # Composición: end compuesto tipa la PARTE (EAID_4→no, EAID_3=Producto)
    # En el test el end compuesto (EAID_E4) tipa Producto (parte) →
    # el todo es Pedido → origen=Pedido, destino=Producto
    comp = next(r for r in relaciones if r["tipo"] == "COMPOSICION")
    assert comp["origen"] == "Pedido" and comp["destino"] == "Producto", comp
    assert comp["multiplicidad_origen"] == "1"
    assert comp["multiplicidad_destino"] == "1..*"

    # Asociación realiza: Pedido(0..*) -- Cliente(1)
    # (se excluye la relación de la clase de asociación LineaPedido)
    asoc = next(
        r for r in relaciones
        if r["tipo"] == "ASOCIACION" and r.get("clase_asociacion") is None
    )
    assert {asoc["origen"], asoc["destino"]} == {"Cliente", "Pedido"}
    assert asoc["nombre_asociacion"] == "realiza"

    # Generalización: Pedido hereda de Cliente
    gen = next(r for r in relaciones if r["tipo"] == "GENERALIZACION")
    assert gen["origen"] == "Pedido" and gen["destino"] == "Cliente"

    # Dependencia: Pedido → Producto
    dep = next(r for r in relaciones if r["tipo"] == "DEPENDENCIA")
    assert dep["origen"] == "Pedido" and dep["destino"] == "Producto"

    # Clase de asociación LineaPedido → UNA relación Pedido—Producto
    # con clase_asociacion = LineaPedido (estilo EA: línea discontinua)
    ac = next(
        r for r in relaciones if r.get("clase_asociacion") == "LineaPedido"
    )
    assert {ac["origen"], ac["destino"]} == {"Pedido", "Producto"}
    assert ac["tipo"] == "ASOCIACION"
    # No debe haber relaciones directas con la clase intermedia
    assert not [
        r for r in relaciones
        if r["origen"] == "LineaPedido" or r["destino"] == "LineaPedido"
    ]


# ======================================================================
# Round-trip formato DevForge
# ======================================================================
class _FakeAttr:
    def __init__(self, id, nombre, tipo, vis="-", est=False, valor=None, orden=0):
        self.id = id
        self.nombre = nombre
        self.tipo_dato = tipo
        self.visibilidad = vis
        self.es_estatico = est
        self.valor_defecto = valor
        self.orden = orden


class _FakeParam:
    def __init__(self, id, nombre, tipo, orden=0):
        self.id = id
        self.nombre = nombre
        self.tipo_dato = tipo
        self.orden = orden


class _FakeOp:
    def __init__(self, id, nombre, retorno="void", vis="+", orden=0, params=None):
        self.id = id
        self.nombre = nombre
        self.tipo_retorno = retorno
        self.visibilidad = vis
        self.es_estatico = False
        self.orden = orden
        self.parametros = params or []


class _FakeClase:
    def __init__(self, **kw):
        self.id = kw["id"]
        self.nombre = kw["nombre"]
        self.es_abstracta = kw.get("es_abstracta", False)
        self.estereotipo = kw.get("estereotipo")
        self.pos_x = kw.get("pos_x", 0)
        self.pos_y = kw.get("pos_y", 0)
        self.atributos = kw.get("atributos", [])
        self.operaciones = kw.get("operaciones", [])


class _FakeRel:
    def __init__(self, **kw):
        self.id = kw["id"]
        self.id_clase_origen = kw["id_clase_origen"]
        self.id_clase_destino = kw["id_clase_destino"]
        self.tipo_relacion = kw["tipo_relacion"]
        self.multiplicidad_origen = kw.get("multiplicidad_origen")
        self.multiplicidad_destino = kw.get("multiplicidad_destino")
        self.nombre_asociacion = kw.get("nombre_asociacion")
        self.rol_origen = kw.get("rol_origen")
        self.rol_destino = kw.get("rol_destino")
        self.clase_asociacion_id = kw.get("clase_asociacion_id")


class _FakeDiagrama:
    def __init__(self, **kw):
        self.id = 1
        self.nombre = "Sistema de Ventas"
        self.version_uml = "2.5.1"
        self.numero_version = 1
        self.clases = kw.get("clases", [])
        self.interfaces = kw.get("interfaces", [])
        self.relaciones = kw.get("relaciones", [])


def test_roundtrip_devforge():
    diagrama = _FakeDiagrama(
        clases=[
            _FakeClase(
                id=10,
                nombre="Cliente",
                pos_x=40,
                pos_y=60,
                atributos=[
                    _FakeAttr(101, "nombre", "String", "-", False, None, 0),
                    _FakeAttr(102, "edad", "Integer", "-", False, None, 1),
                ],
                operaciones=[
                    _FakeOp(
                        201,
                        "registrarse",
                        "Boolean",
                        "+",
                        0,
                        [_FakeParam(301, "email", "String", 0)],
                    )
                ],
            ),
            _FakeClase(id=11, nombre="Pedido", pos_x=320, pos_y=60),
        ],
        relaciones=[
            _FakeRel(
                id=500,
                id_clase_origen=11,
                id_clase_destino=10,
                tipo_relacion="COMPOSICION",
                multiplicidad_origen="1",
                multiplicidad_destino="0..*",
                nombre_asociacion="contiene",
                rol_origen=None,
                rol_destino="lineas",
            ),
            _FakeRel(
                id=501,
                id_clase_origen=10,
                id_clase_destino=11,
                tipo_relacion="ASOCIACION",
                multiplicidad_origen="1",
                multiplicidad_destino="1..*",
            ),
        ],
    )

    # --- Export en formato DevForge y re-import ---
    xmi = diagrama_a_xmi(diagrama, formato="devforge")
    assert "Cliente" in xmi and "Pedido" in xmi
    estructura = xmi_a_estructura(xmi)
    assert sorted(c["nombre"] for c in estructura["clases"]) == [
        "Cliente",
        "Pedido",
    ]
    cliente = estructura["clases"][0]
    assert len(cliente["atributos"]) == 2
    assert cliente["atributos"][0]["tipo_dato"] == "String"
    assert len(cliente["operaciones"]) == 1
    assert cliente["operaciones"][0]["parametros"][0]["nombre"] == "email"

    rels = {(r["origen"], r["destino"], r["tipo"]) for r in estructura["relaciones"]}
    assert ("Pedido", "Cliente", "COMPOSICION") in rels
    assert ("Cliente", "Pedido", "ASOCIACION") in rels
    comp = next(
        r for r in estructura["relaciones"] if r["tipo"] == "COMPOSICION"
    )
    assert comp["multiplicidad_origen"] == "1"
    assert comp["multiplicidad_destino"] == "0..*"
    assert comp["rol_destino"] == "lineas"

    # --- Export EA y re-import (EA 1.1) ---
    xmi_ea = diagrama_a_xmi(diagrama, formato="ea")
    assert "XMI.content" in xmi_ea
    assert "<UML:Class" in xmi_ea
    estructura_ea = xmi_a_estructura(xmi_ea)
    assert sorted(c["nombre"] for c in estructura_ea["clases"]) == [
        "Cliente",
        "Pedido",
    ]
    comp_ea = next(
        r for r in estructura_ea["relaciones"] if r["tipo"] == "COMPOSICION"
    )
    assert comp_ea["origen"] == "Pedido" and comp_ea["destino"] == "Cliente"

    # La generalización/dependencia se exportan con sus tags EA
    diagrama2 = _FakeDiagrama(
        clases=[
            _FakeClase(id=20, nombre="Hija"),
            _FakeClase(id=21, nombre="Padre"),
        ],
        relaciones=[
            _FakeRel(
                id=600,
                id_clase_origen=20,
                id_clase_destino=21,
                tipo_relacion="GENERALIZACION",
            ),
            _FakeRel(
                id=601,
                id_clase_origen=20,
                id_clase_destino=21,
                tipo_relacion="DEPENDENCIA",
            ),
            _FakeRel(
                id=602,
                id_clase_origen=20,
                id_clase_destino=21,
                tipo_relacion="REALIZACION",
            ),
        ],
    )
    xmi_ea2 = diagrama_a_xmi(diagrama2, formato="ea")
    assert "<UML:Generalization" in xmi_ea2
    assert "<UML:Dependency" in xmi_ea2
    assert "<UML:Abstraction" in xmi_ea2

    estructura2 = xmi_a_estructura(xmi_ea2)
    tipos = {r["tipo"]: r for r in estructura2["relaciones"]}
    assert tipos["GENERALIZACION"]["origen"] == "Hija"
    assert tipos["GENERALIZACION"]["destino"] == "Padre"
    assert tipos["DEPENDENCIA"]["origen"] == "Hija"
    assert tipos["REALIZACION"]["origen"] == "Hija"


def test_multiplicidades_especiales_ea():
    """EA usa multiplicidades como '2..*' que deben pasar tal cual."""
    xml = XMI_EA_11.replace('multiplicity="1..*" name="inscribeA"',
                            'multiplicity="2..*" name="inscribeA"')
    estructura = xmi_a_estructura(xml)
    asoc = [
        r
        for r in estructura["relaciones"]
        if r.get("rol_origen") == "inscribeA"
    ]
    assert asoc
    assert asoc[0]["multiplicidad_origen"] == "2..*"


def test_clase_asociacion_roundtrip():
    """
    Association Class (tabla intermedia M:N) estilo EA 15:
    - DevForge → EA 1.1: la asociación lleva taggedValue "associationclass"
      hacia la clase intermedia (y la clase, hacia la asociación).
    - Re-importar ese XMI devuelve UNA relación Alumno—Curso con
      clase_asociacion = Inscripcion.
    - Round-trip en formato DevForge propio.
    """
    diagrama = _FakeDiagrama(
        clases=[
            _FakeClase(id=30, nombre="Alumno", pos_x=40, pos_y=60),
            _FakeClase(id=31, nombre="Curso", pos_x=320, pos_y=60),
            _FakeClase(
                id=32,
                nombre="Inscripcion",
                pos_x=180,
                pos_y=220,
                atributos=[_FakeAttr(401, "fecha", "Date", "-")],
            ),
        ],
        relaciones=[
            _FakeRel(
                id=700,
                id_clase_origen=30,
                id_clase_destino=31,
                tipo_relacion="ASOCIACION",
                multiplicidad_origen="1..*",
                multiplicidad_destino="1..*",
                nombre_asociacion="inscribe",
                clase_asociacion_id=32,
            ),
        ],
    )

    # --- Formato DevForge: round-trip con clase_asociacion ---
    xmi_df = diagrama_a_xmi(diagrama, formato="devforge")
    assert 'associationClass="clase_32"' in xmi_df
    est_df = xmi_a_estructura(xmi_df)
    ac_df = [
        r for r in est_df["relaciones"]
        if r.get("clase_asociacion") == "Inscripcion"
    ]
    assert ac_df, est_df["relaciones"]
    assert {ac_df[0]["origen"], ac_df[0]["destino"]} == {"Alumno", "Curso"}
    assert ac_df[0]["multiplicidad_origen"] == "1..*"
    assert ac_df[0]["multiplicidad_destino"] == "1..*"

    # --- Formato EA 1.1: taggedValue associationclass en ambos lados ---
    xmi_ea = diagrama_a_xmi(diagrama, formato="ea")
    assert 'tag="associationclass"' in xmi_ea
    est_ea = xmi_a_estructura(xmi_ea)
    ac_ea = [
        r for r in est_ea["relaciones"]
        if r.get("clase_asociacion") == "Inscripcion"
    ]
    assert ac_ea, est_ea["relaciones"]
    assert {ac_ea[0]["origen"], ac_ea[0]["destino"]} == {"Alumno", "Curso"}
    assert ac_ea[0]["nombre_asociacion"] == "inscribe"
    # La clase intermedia queda como clase normal (con sus atributos)
    inscripciones = [
        c for c in est_ea["clases"] if c["nombre"] == "Inscripcion"
    ]
    assert inscripciones and inscripciones[0]["atributos"][0]["nombre"] == "fecha"


if __name__ == "__main__":
    import traceback

    fallas = 0
    for fn in [test_ea11_import_completo, test_uml21_import,
               test_roundtrip_devforge, test_multiplicidades_especiales_ea,
               test_clase_asociacion_roundtrip]:
        try:
            fn()
            print(f"PASS  {fn.__name__}")
        except AssertionError:
            fallas += 1
            print(f"FAIL  {fn.__name__}")
            traceback.print_exc()
    sys.exit(1 if fallas else 0)
