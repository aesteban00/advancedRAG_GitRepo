# ============================================================
#  ontology.py  -  taxonomia, ontologia y relaciones del grafo (v3)
#
#  La ONTOLOGIA gobierna el grafo: que tipos de entidad existen, que atributos
#  llevan, que tipos de relacion hay y entre que tipos se permiten (dominio ->
#  rango). La TAXONOMIA es un arbol de categorias que clasifica las entidades.
#
#  Ventaja MongoDB: la ontologia vive en una coleccion (versionada, con una sola
#  version activa garantizada por un indice unico parcial) y se TRADUCE a un
#  $jsonSchema que MongoDB aplica sobre el grafo (collMod). Lo que un documento
#  puede validar por si solo lo valida la base de datos; lo que depende de otros
#  documentos (dominio/rango de una relacion) lo valida una agregacion
#  ($lookup), y se muestra en la pestaña Ontologia.
#
#  Fuente de verdad: los modelos Pydantic de este fichero. De ellos salen el
#  prompt del Grafo LLM, el $jsonSchema y el formulario de la UI.
# ============================================================

from __future__ import annotations

import re
import time
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field, model_validator

import config
import db

ANY = "*"  # en dominio/rango: cualquier tipo de entidad


# ------------------------- Modelos (Pydantic) -------------------------
class AttributeDef(BaseModel):
    name: str = Field(pattern=r"^[a-z][a-z0-9_]{0,39}$")
    type: Literal["string", "number", "boolean", "date"] = "string"
    required: bool = False
    description: str = ""


class EntityTypeDef(BaseModel):
    name: str = Field(pattern=r"^[A-Z][A-Za-z0-9]{0,39}$")
    description: str = ""
    taxon: str | None = None          # nodo de la taxonomia por defecto (path "A/B/C")
    attributes: list[AttributeDef] = []
    id_rule: str = ""                 # convencion del _id (texto para el prompt)


class RelationTypeDef(BaseModel):
    name: str = Field(pattern=r"^[A-Z][A-Z0-9_]{0,39}$")
    domain: list[str] = [ANY]         # tipos de entidad origen permitidos
    range: list[str] = [ANY]          # tipos de entidad destino permitidos
    description: str = ""


class TaxonNode(BaseModel):
    path: str = Field(pattern=r"^[A-Za-z0-9 _-]+(/[A-Za-z0-9 _-]+)*$")   # "Tecnologia/BaseDeDatos"
    label: str = ""
    description: str = ""


class Ontology(BaseModel):
    version: int = 1
    name: str = "default"
    taxonomy: list[TaxonNode] = []
    entity_types: list[EntityTypeDef]
    relation_types: list[RelationTypeDef]
    strict: bool = True   # True: lo que no encaja se descarta/rechaza; False: se guarda marcado como "unvalidated"

    @model_validator(mode="after")
    def check_refs(self):
        names = [t.name for t in self.entity_types]
        if len(set(names)) != len(names):
            raise ValueError("Hay tipos de entidad repetidos.")
        rels = [r.name for r in self.relation_types]
        if len(set(rels)) != len(rels):
            raise ValueError("Hay tipos de relacion repetidos.")
        paths = [n.path for n in self.taxonomy]
        if len(set(paths)) != len(paths):
            raise ValueError("Hay nodos de taxonomia repetidos.")
        for p in paths:
            if "/" in p and p.rsplit("/", 1)[0] not in paths:
                raise ValueError(f"El nodo «{p}» no tiene padre en la taxonomia.")
        known = set(names) | {ANY}
        for r in self.relation_types:
            for t in r.domain + r.range:
                if t not in known:
                    raise ValueError(f"La relacion {r.name} usa el tipo desconocido «{t}».")
        for t in self.entity_types:
            if t.taxon and t.taxon not in paths:
                raise ValueError(f"El tipo {t.name} usa el taxon desconocido «{t.taxon}».")
        return self


# ------------------------- Ontologia por defecto -------------------------
def _default() -> Ontology:
    T = lambda n, d, taxon, idr="": EntityTypeDef(name=n, description=d, taxon=taxon, id_rule=idr)
    types = [
        T("Repository", "Repositorio de codigo", "Tecnologia/Codigo", "owner/repo en minusculas"),
        T("Library", "Libreria o paquete", "Tecnologia/Libreria", "nombre del paquete en minusculas"),
        T("Database", "Base de datos", "Tecnologia/BaseDeDatos", "nombre canonico (MongoDB, Redis...)"),
        T("Service", "Servicio externo o interno", "Tecnologia/Servicio", "nombre canonico (Kafka, AWS...)"),
        T("Endpoint", "Endpoint HTTP", "Tecnologia/Servicio", "'GET /ruta @ owner/repo'"),
        T("Team", "Equipo o squad", "Negocio/Equipo", "tal cual en CODEOWNERS"),
        T("File", "Fichero de codigo", "Tecnologia/Codigo", "owner/repo/ruta"),
        T("Class", "Clase", "Tecnologia/Codigo", "owner/repo/ruta::Nombre"),
        T("Function", "Funcion o metodo", "Tecnologia/Codigo", "owner/repo/ruta::Nombre"),
        T("Document", "Documento", "Documentacion", "nombre del fichero"),
        T("Concept", "Concepto, regla, decision o tema", None),
        T("Person", "Persona", "Negocio/Persona"),
        T("Organization", "Organizacion", "Negocio/Organizacion"),
    ]
    R = lambda n, d, r, desc="": RelationTypeDef(name=n, domain=d, range=r, description=desc)
    rels = [
        R("DEPENDS_ON", ["Repository"], ["Library", "Repository"], "El repo depende de una libreria u otro repo"),
        R("USES_DATABASE", ["Repository", "Service"], ["Database"], "Usa una base de datos"),
        R("USES_SERVICE", ["Repository", "Document", "Service"], ["Service"], "Usa un servicio"),
        R("EXPOSES_ENDPOINT", ["Repository", "File"], ["Endpoint"], "Expone un endpoint"),
        R("CALLS_ENDPOINT", ["Repository"], ["Endpoint"], "Consume un endpoint"),
        R("OWNED_BY", ["Repository"], ["Team", "Organization", "Person"], "Propietario"),
        R("CONTAINS", ["Repository", "File", "Document"], ["File", "Class", "Function", "Concept"], "Contiene"),
        R("DEFINES", ["File"], ["Class", "Function", "Endpoint"], "Define"),
        R("CALLS", ["Function"], ["Function"], "Llama a"),
        R("IMPORTS", ["File"], ["Library"], "Importa"),
        R("DOCUMENTS", ["Document"], ["Repository", "Service", "Library", "Concept"], "El documento describe"),
        R("RELATED_TO", [ANY], [ANY], "Relacion generica"),
    ]
    tax = [("Tecnologia", "Tecnología"), ("Tecnologia/BaseDeDatos", "Bases de datos"), ("Tecnologia/Libreria", "Librerías"),
           ("Tecnologia/Servicio", "Servicios"), ("Tecnologia/Codigo", "Código"), ("Negocio", "Negocio"),
           ("Negocio/Organizacion", "Organizaciones"), ("Negocio/Equipo", "Equipos"), ("Negocio/Persona", "Personas"),
           ("Documentacion", "Documentación")]
    return Ontology(name="default", taxonomy=[TaxonNode(path=p, label=l) for p, l in tax],
                    entity_types=types, relation_types=rels)


DEFAULT_ONTOLOGY = _default()


# ------------------------- Almacenamiento versionado -------------------------
_cache = {"o": None, "t": 0.0}


def _coll():
    return db.coll(config.COLL_ONTOLOGY)


def ensure_indexes() -> None:
    # Ventaja MongoDB: solo puede haber UNA version activa por nombre; lo garantiza un indice unico parcial.
    _coll().create_index([("name", 1)], unique=True, partialFilterExpression={"status": "active"},
                         name="one_active_per_name")


def _doc(o: Ontology, status: str) -> dict:
    return {"_id": f"{o.name}:v{o.version}", "name": o.name, "version": o.version, "status": status,
            "created_at": datetime.now(timezone.utc), "ontology": o.model_dump()}


def list_versions(name: str = "default") -> list[dict]:
    return [{"id": d["_id"], "version": d["version"], "status": d["status"],
             "created_at": d["created_at"].isoformat(), "types": len(d["ontology"]["entity_types"]),
             "relations": len(d["ontology"]["relation_types"])}
            for d in _coll().find({"name": name}).sort("version", -1)]


def get_version(version_id: str) -> Ontology:
    d = _coll().find_one({"_id": version_id})
    if not d:
        raise ValueError(f"Version no encontrada: {version_id}")
    return Ontology.model_validate({**d["ontology"], "version": d["version"]})


def get_active(name: str = "default", use_cache: bool = True) -> Ontology:
    """Ontologia activa (con cache de 30 s). Si no existe ninguna, activa la ontologia por defecto."""
    if use_cache and _cache["o"] is not None and time.time() - _cache["t"] < 30:
        return _cache["o"]
    d = _coll().find_one({"name": name, "status": "active"})
    if d:
        o = Ontology.model_validate({**d["ontology"], "version": d["version"]})
    else:
        ensure_indexes()
        o = DEFAULT_ONTOLOGY.model_copy(update={"version": 1})
        _coll().replace_one({"_id": f"{o.name}:v1"}, _doc(o, "draft"), upsert=True)
        activate(f"{o.name}:v1")
    _cache.update(o=o, t=time.time())
    return o


def save_draft(o: Ontology) -> str:
    """Guarda una nueva version en borrador (version = ultima + 1). Pydantic ya valido el contenido."""
    last = _coll().find_one({"name": o.name}, sort=[("version", -1)])
    o = o.model_copy(update={"version": (last["version"] + 1) if last else 1})
    doc = _doc(o, "draft")
    _coll().insert_one(doc)
    return doc["_id"]


def activate(version_id: str) -> dict:
    """Pasa la activa a 'archived', esta a 'active' (transaccion) y aplica su $jsonSchema al grafo."""
    o = get_version(version_id)
    ensure_indexes()
    client = db.get_db().client

    def txn(session):
        _coll().update_many({"name": o.name, "status": "active"}, {"$set": {"status": "archived"}}, session=session)
        _coll().update_one({"_id": version_id}, {"$set": {"status": "active"}}, session=session)

    with client.start_session() as s:
        s.with_transaction(txn)
    _cache.update(o=None, t=0.0)
    return apply_schema(o)


# ------------------------- Prompt del Grafo LLM -------------------------
def prompt_block(o: Ontology) -> str:
    lines = ["# ONTOLOGIA (obligatoria)", "Usa SOLO estos tipos de entidad y de relacion.", "", "## Tipos de entidad"]
    for t in o.entity_types:
        attrs = ", ".join(a.name + ("*" if a.required else "") for a in t.attributes)
        lines.append(f"- {t.name}: {t.description}" + (f" | _id: {t.id_rule}" if t.id_rule else "")
                     + (f" | atributos: {attrs}" if attrs else "") + (f" | taxon: {t.taxon}" if t.taxon else ""))
    lines += ["", "## Relaciones permitidas (origen -> destino)"]
    for r in o.relation_types:
        dom = "cualquiera" if ANY in r.domain else "|".join(r.domain)
        rng = "cualquiera" if ANY in r.range else "|".join(r.range)
        lines.append(f"- {r.name}: {dom} -> {rng}" + (f" ({r.description})" if r.description else ""))
    if o.taxonomy:
        lines += ["", "## Taxonomia (campo taxon)", ", ".join(n.path for n in o.taxonomy)]
    lines += ["", "Reglas: no inventes tipos; si una relacion no encaja en dominio y rango, no la emitas; "
                  "usa en cada entidad el campo `taxon` mas especifico que aplique."]
    return "\n".join(lines)


# ------------------------- $jsonSchema (validacion por documento) -------------------------
def to_json_schema(o: Ontology) -> dict:
    """$jsonSchema que MongoDB aplica a cada entidad del grafo. Solo draft-4 (MongoDB no soporta if/then):
    'si type == X entonces atributos requeridos' se expresa con anyOf."""
    types = [t.name for t in o.entity_types]
    rels = [r.name for r in o.relation_types]
    props: dict = {
        "_id": {"bsonType": "string", "minLength": 1},
        "type": {"enum": types},
        "attributes": {"bsonType": "object",
                       "properties": {"sources": {"bsonType": "array", "minItems": 1,
                                                  "items": {"bsonType": "string", "pattern": "^(file|github):"}}},
                       "additionalProperties": {"bsonType": "array"}},   # todos los atributos son listas
        "relationships": {"bsonType": "object", "properties": {
            "target_ids": {"bsonType": "array", "items": {"bsonType": "string"}},
            "types": {"bsonType": "array", "items": {"enum": rels}},
            "attributes": {"bsonType": "array"}}},
    }
    if o.taxonomy:
        props["taxon"] = {"enum": [n.path for n in o.taxonomy]}
    schema: dict = {"bsonType": "object", "required": ["_id", "type", "attributes"], "properties": props}
    per_type = []
    for t in o.entity_types:
        req = [a.name for a in t.attributes if a.required]
        if req:
            per_type.append({"anyOf": [{"properties": {"type": {"not": {"enum": [t.name]}}}},
                                       {"properties": {"attributes": {"required": [f for f in req]}}}]})
    if per_type:
        schema["allOf"] = per_type
    return schema


def apply_schema(o: Ontology) -> dict:
    """collMod: el validador se aplica al activar una version (no en cada escritura)."""
    action = "error" if o.strict else "warn"
    db.get_db().command({"collMod": config.COLL_GRAPH, "validator": {"$jsonSchema": to_json_schema(o)},
                         "validationLevel": "moderate", "validationAction": action})
    return {"validator": "applied", "action": action, "level": "moderate"}


# ------------------------- Informe de validacion (entre documentos) -------------------------
def _edges_pipeline() -> list[dict]:
    """Una fila por arista: origen (tipo), relacion, destino (_id y tipo). Todo dentro de MongoDB."""
    return [
        {"$match": {"relationships.target_ids.0": {"$exists": True}}},
        {"$project": {"type": 1, "edges": {"$map": {
            "input": {"$range": [0, {"$size": "$relationships.target_ids"}]}, "as": "i",
            "in": {"i": "$$i", "to": {"$arrayElemAt": ["$relationships.target_ids", "$$i"]},
                   "rel": {"$arrayElemAt": [{"$ifNull": ["$relationships.types", []]}, "$$i"]}}}}}},
        {"$unwind": "$edges"},
        {"$lookup": {"from": config.COLL_GRAPH, "localField": "edges.to", "foreignField": "_id", "as": "dst",
                     "pipeline": [{"$project": {"type": 1}}]}},
        {"$project": {"src": "$type", "idx": "$edges.i", "rel": "$edges.rel", "to": "$edges.to",
                      "dst": {"$arrayElemAt": ["$dst.type", 0]}}},
    ]


def _count_and_sample(coll, pipeline: list[dict], limit: int) -> tuple[int, list[dict]]:
    res = list(coll.aggregate(pipeline + [{"$facet": {"n": [{"$count": "n"}], "s": [{"$limit": limit}]}}]))[0]
    return (res["n"][0]["n"] if res["n"] else 0), res["s"]


def validation_report(o: Ontology, limit: int = 20) -> dict:
    coll = db.coll(config.COLL_GRAPH)
    types = [t.name for t in o.entity_types]
    rels = [r.name for r in o.relation_types]
    summary, samples = {}, {}

    # 1) tipos de entidad desconocidos
    n, s = _count_and_sample(coll, [{"$match": {"type": {"$nin": types}}}, {"$project": {"type": 1}}], limit)
    summary["tipo_desconocido"], samples["tipo_desconocido"] = n, [{"id": x["_id"], "type": x.get("type")} for x in s]

    # 2) relaciones con tipo desconocido
    n, s = _count_and_sample(coll, _edges_pipeline() + [{"$match": {"rel": {"$nin": rels}}}], limit)
    summary["relacion_desconocida"] = n
    samples["relacion_desconocida"] = [{"id": x["_id"], "rel": x["rel"], "to": x["to"], "index": x["idx"]} for x in s]

    # 3) dominio / rango (solo relaciones conocidas y destinos que existen)
    rules = []
    for r in o.relation_types:
        conds = []
        if ANY not in r.domain:
            conds.append({"src": {"$nin": r.domain}})
        if ANY not in r.range:
            conds.append({"dst": {"$nin": r.range}})
        if conds:
            rules.append({"rel": r.name, "$or": conds})
    if rules:
        n, s = _count_and_sample(coll, _edges_pipeline() + [{"$match": {"dst": {"$ne": None}, "$or": rules}}], limit)
    else:
        n, s = 0, []
    summary["dominio_rango"] = n
    samples["dominio_rango"] = [{"id": x["_id"], "rel": x["rel"], "to": x["to"], "src": x["src"], "dst": x["dst"],
                                 "index": x["idx"]} for x in s]

    # 4) aristas colgantes (el destino no existe como entidad)
    n, s = _count_and_sample(coll, _edges_pipeline() + [{"$match": {"dst": None}}], limit)
    summary["destino_inexistente"] = n
    samples["destino_inexistente"] = [{"id": x["_id"], "rel": x["rel"], "to": x["to"], "index": x["idx"]} for x in s]

    # 5) atributos obligatorios ausentes
    miss_n, miss_s = 0, []
    for t in o.entity_types:
        req = [a.name for a in t.attributes if a.required]
        if req:
            n, s = _count_and_sample(coll, [{"$match": {"type": t.name, "$or": [{f"attributes.{a}.0": {"$exists": False}} for a in req]}},
                                            {"$project": {"type": 1}}], limit)
            miss_n += n
            miss_s += [{"id": x["_id"], "type": t.name, "required": req} for x in s]
    summary["atributo_obligatorio"], samples["atributo_obligatorio"] = miss_n, miss_s[:limit]

    # 6) sin taxon (solo si hay taxonomia y el tipo no tiene taxon por defecto)
    if o.taxonomy:
        # Toda entidad sin taxon cuenta (aunque su tipo tenga taxon por defecto: ese solo se aplica a las NUEVAS;
        # las existentes se corrigen con apply_default_taxons).
        n, s = _count_and_sample(coll, [{"$match": {"taxon": {"$in": [None, ""]}}}, {"$project": {"type": 1}}], limit)
    else:
        n, s = 0, []
    summary["sin_taxon"], samples["sin_taxon"] = n, [{"id": x["_id"], "type": x.get("type")} for x in s]

    return {"summary": summary, "samples": samples, "valid": all(v == 0 for v in summary.values()),
            "total_entities": coll.estimated_document_count()}


def apply_default_taxons(actor: str = "admin") -> dict:
    """Asigna a las entidades SIN taxon el taxon por defecto de su tipo (ontologia activa). Una sola update_many por tipo.
    El taxon por defecto solo se aplica al crear entidades: las que ya existian hay que ponerlas al dia con esto."""
    o = get_active(use_cache=False)
    coll = db.coll(config.COLL_GRAPH)
    valid = {n.path for n in o.taxonomy}
    done = {}
    for t in o.entity_types:
        if t.taxon and t.taxon in valid:
            r = coll.update_many({"type": t.name, "taxon": {"$in": [None, ""]}}, {"$set": {"taxon": t.taxon}})
            if r.modified_count:
                done[t.name] = r.modified_count
    try:
        db.coll(config.COLL_AUDIT).insert_one({"at": datetime.now(timezone.utc), "actor": actor, "admin": True,
                                               "kind": "ontology_default_taxons", "results": done})
    except Exception as exc:
        print(f"[aviso] auditoria de taxones: {exc}")
    return done


# ------------------------- Reparaciones (siempre explicitas) -------------------------
def apply_fixes(fixes: list[dict], actor: str = "admin") -> list[dict]:
    """fixes: [{"action": "retype|set_taxon|drop_relation|delete_entity", "id": ..., ...}]. Se registran en audit_log."""
    import graph_store
    o = get_active(use_cache=False)
    coll = db.coll(config.COLL_GRAPH)
    out = []
    for f in fixes:
        try:
            act, eid = f.get("action"), f.get("id")
            if act == "retype":
                if f.get("type") not in [t.name for t in o.entity_types]:
                    raise ValueError("Tipo no permitido por la ontologia.")
                r = coll.update_one({"_id": eid}, {"$set": {"type": f["type"]}})
            elif act == "set_taxon":
                if f.get("taxon") not in [n.path for n in o.taxonomy]:
                    raise ValueError("Taxon no existe en la taxonomia.")
                r = coll.update_one({"_id": eid}, {"$set": {"taxon": f["taxon"]}})
            elif act == "drop_relation":
                d = coll.find_one({"_id": eid}, {"relationships": 1})
                i = int(f["index"])
                rel = (d or {}).get("relationships", {})
                if not d or not 0 <= i < len(rel.get("target_ids", [])):
                    raise ValueError("Relacion no encontrada.")
                new = {k: [x for j, x in enumerate(rel.get(k, [])) if j != i] for k in ("target_ids", "types", "attributes")}
                r = coll.update_one({"_id": eid}, {"$set": {"relationships": new}})
            elif act == "delete_entity":
                r = coll.delete_one({"_id": eid})
                for d in coll.find({"relationships.target_ids": eid}, {"relationships": 1}):
                    new, _ = graph_store._drop_targets(d["relationships"], {eid})
                    coll.update_one({"_id": d["_id"]}, {"$set": {"relationships": new}})
            else:
                raise ValueError("Accion desconocida.")
            out.append({**f, "ok": True})
        except Exception as exc:
            out.append({**f, "ok": False, "error": str(exc)})
    try:
        db.coll(config.COLL_AUDIT).insert_one({"at": datetime.now(timezone.utc), "actor": actor, "admin": True,
                                               "kind": "ontology_fixes", "results": out})
    except Exception as exc:
        print(f"[aviso] auditoria de reparaciones: {exc}")
    return out
