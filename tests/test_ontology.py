import pytest
from pydantic import ValidationError

import graph_store
import ontology as ont


def small(strict=True, **kw):
    return ont.Ontology(
        strict=strict,
        taxonomy=[ont.TaxonNode(path="Tec"), ont.TaxonNode(path="Tec/Lib")],
        entity_types=[ont.EntityTypeDef(name="Repository", taxon="Tec"),
                      ont.EntityTypeDef(name="Library", taxon="Tec/Lib",
                                        attributes=[ont.AttributeDef(name="version", required=kw.get("req", False))]),
                      ont.EntityTypeDef(name="Database")],
        relation_types=[ont.RelationTypeDef(name="DEPENDS_ON", domain=["Repository"], range=["Library"]),
                        ont.RelationTypeDef(name="RELATED_TO")])


def test_referencias_invalidas_se_rechazan():
    with pytest.raises(ValidationError):   # dominio con tipo que no existe
        ont.Ontology(entity_types=[ont.EntityTypeDef(name="A")],
                     relation_types=[ont.RelationTypeDef(name="R", domain=["B"], range=["A"])])
    with pytest.raises(ValidationError):   # taxon sin padre
        ont.Ontology(taxonomy=[ont.TaxonNode(path="A/B")], entity_types=[], relation_types=[])
    with pytest.raises(ValidationError):   # nombre mal formado
        ont.EntityTypeDef(name="minuscula")
    with pytest.raises(ValidationError):   # tipos repetidos
        ont.Ontology(entity_types=[ont.EntityTypeDef(name="A"), ont.EntityTypeDef(name="A")], relation_types=[])


def test_ontologia_por_defecto_es_valida_y_el_prompt_la_describe():
    o = ont.DEFAULT_ONTOLOGY
    block = ont.prompt_block(o)
    for t in o.entity_types:
        assert t.name in block
    assert "DEPENDS_ON: Repository -> Library|Repository" in block and "Tecnologia/BaseDeDatos" in block


def test_json_schema_enum_arrays_y_requeridos():
    s = ont.to_json_schema(small(req=True))
    assert s["properties"]["type"]["enum"] == ["Repository", "Library", "Database"]
    assert s["properties"]["attributes"]["additionalProperties"] == {"bsonType": "array"}
    assert s["properties"]["relationships"]["properties"]["types"]["items"]["enum"] == ["DEPENDS_ON", "RELATED_TO"]
    assert s["properties"]["taxon"]["enum"] == ["Tec", "Tec/Lib"]
    assert "allOf" in s                      # Library tiene un atributo obligatorio
    assert "allOf" not in ont.to_json_schema(small(req=False))


def ent(i, t, rel=None, **kw):
    r = rel or []
    return {"_id": i, "type": t, "attributes": kw.get("attrs", {"sources": ["file:x.pdf"]}),
            "relationships": {"target_ids": [x[0] for x in r], "types": [x[1] for x in r], "attributes": [{} for _ in r]}}


def test_conform_estricto():
    o = small()
    ok, rej = graph_store.conform(
        [ent("acme/api", "Repository", [("fastapi", "DEPENDS_ON"), ("fastapi", "INVENTADA")]),
         ent("fastapi", "Library"), ent("x", "Banana"),
         ent("acme/web", "Repository", [("MongoDB", "DEPENDS_ON")]), ent("MongoDB", "Database")], o, known_types={})
    ids = [e["_id"] for e in ok]
    assert "x" not in ids                                                    # tipo no permitido
    api = next(e for e in ok if e["_id"] == "acme/api")
    assert api["relationships"]["types"] == ["DEPENDS_ON"]                   # la relacion inventada se descarta
    web = next(e for e in ok if e["_id"] == "acme/web")
    assert web["relationships"]["target_ids"] == []                          # rango violado: Database no es Library
    assert api["taxon"] == "Tec" and next(e for e in ok if e["_id"] == "fastapi")["taxon"] == "Tec/Lib"
    assert {r["reason"].split(":")[0] for r in rej} >= {"tipo no permitido", "relacion no permitida"}


def test_conform_dominio_origen_y_normalizacion_de_id():
    o = small()
    ok, rej = graph_store.conform([ent("FastAPI", "Library", [("acme/api", "DEPENDS_ON")]), ent("acme/api", "Repository")],
                                  o, known_types={})
    lib = next(e for e in ok if e["type"] == "Library")
    assert lib["_id"] == "fastapi"                                           # minusculas mecanicas
    assert lib["relationships"]["target_ids"] == []                          # origen Library fuera del dominio
    assert any("dominio" in r["reason"] for r in rej)


def test_conform_no_estricto_marca_en_lugar_de_descartar():
    o = small(strict=False)
    ok, rej = graph_store.conform([ent("x", "Banana", [("y", "INVENTADA")])], o, known_types={})
    assert rej == [] and ok[0]["attributes"]["validation"] == ["unvalidated"]


def test_conform_atributo_obligatorio():
    o = small(req=True)
    ok, rej = graph_store.conform([ent("fastapi", "Library")], o, known_types={})
    assert ok == [] and "faltan atributos" in rej[0]["reason"]
    ok, _ = graph_store.conform([ent("fastapi", "Library", attrs={"sources": ["file:x"], "version": ["1.0"]})], o, known_types={})
    assert len(ok) == 1
