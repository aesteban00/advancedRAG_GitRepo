# ============================================================
#  facets.py  -  campos dinamicos (facetas) calculados desde el grafo (v3)
#
#  Una FACETA es un valor derivado del grafo que se guarda en los metadatos del chunk
#  y sirve de filtro de la busqueda hibrida:
#     search_facets    {faceta: valor | [valores]}      -> filtros de $search (BM25)
#     search_facets_kv ["faceta=valor", ...]            -> filtro de $vectorSearch
#
#  Regla de oro: añadir, editar o quitar una faceta NO modifica ningun indice. Los indices
#  se definieron una sola vez (setup_indexes): BM25 indexa cualquier subcampo de search_facets
#  con un typeSet dinamico, y el vectorial filtra por un unico path (search_facets_kv).
#  Escribir facetas tampoco re-embebe nada: autoEmbed solo recalcula si cambia el texto.
#
#  Las facetas son por FUENTE (documento o repo): el grafo guarda de que fuente sale cada
#  entidad, no el fragmento; un chunk hereda las entidades de todo su documento.
# ============================================================

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator
from pymongo import UpdateOne

import config
import db

CHUNK_COLLECTIONS = (config.COLL_AUTO, config.COLL_CONTEXT, config.COLL_MULTIMODAL)
RESERVED = {config.SEARCH_FACETS, config.SEARCH_FACETS_KV, "metadata", "text", "embedding"}
KV_MAX = 200   # longitud maxima de "faceta=valor"


# ------------------------- Modelo (Pydantic) -------------------------
class FacetRule(BaseModel):
    kind: Literal["entity_ids", "entity_types", "taxon", "repo", "metadata", "constant"]
    types: list[str] = []                       # entity_ids / entity_types: limitar a estos tipos de entidad
    field: str | None = None                    # metadata: campo de metadata que se copia
    value: str | int | float | bool | None = None   # constant: valor fijo


class FacetDef(BaseModel):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,29}$")
    label: str = ""
    enabled: bool = True
    rule: FacetRule
    vector: bool = True                         # se escribe en search_facets_kv (filtro vectorial)
    bm25: bool = True                           # se escribe en search_facets (filtro BM25)

    @field_validator("id")
    @classmethod
    def not_reserved(cls, v):
        if v in RESERVED:
            raise ValueError(f"«{v}» es un nombre reservado.")
        return v


DEFAULT_FACETS = [
    FacetDef(id="entity", label="Entidad", rule=FacetRule(kind="entity_ids", types=[
        "Repository", "Library", "Database", "Service", "Endpoint", "Team", "Concept", "Person", "Organization"])),
    FacetDef(id="repo", label="Repositorio", rule=FacetRule(kind="repo")),
    FacetDef(id="type", label="Tipo de entidad", enabled=False, rule=FacetRule(kind="entity_types")),   # muy amplia: desactivada
    FacetDef(id="taxon", label="Taxonomía", enabled=False, rule=FacetRule(kind="taxon")),
]


# ------------------------- Definiciones (coleccion facet_definitions) -------------------------
def _coll():
    return db.coll(config.COLL_FACETS)


def get_defs(enabled_only: bool = False) -> list[FacetDef]:
    """Definiciones guardadas; si no hay ninguna, se siembran las de por defecto."""
    docs = list(_coll().find({}).sort("_id", 1))
    if not docs:
        for d in DEFAULT_FACETS:
            save_def(d)
        docs = list(_coll().find({}).sort("_id", 1))
    defs = [FacetDef.model_validate({k: v for k, v in d.items() if k != "_id"} | {"id": d["_id"]}) for d in docs]
    return [d for d in defs if d.enabled] if enabled_only else defs


def save_def(d: FacetDef) -> None:
    _coll().replace_one({"_id": d.id}, d.model_dump(exclude={"id"}), upsert=True)


def delete_def(facet_id: str) -> None:
    _coll().delete_one({"_id": facet_id})


# ------------------------- Normalizacion -------------------------
def _norm(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    return re.sub(r"\s+", " ", str(v)).strip().lower()


def to_kv(facets: dict) -> list[str]:
    """{'entity': ['MongoDB Atlas'], 'priority': 2} -> ['entity=mongodb atlas', 'priority=2'] (clave y valor en minusculas)."""
    out = []
    for k, vals in facets.items():
        for v in (vals if isinstance(vals, (list, tuple)) else [vals]):
            if v is None or v == "":
                continue
            kv = f"{k}={_norm(v)}"[:KV_MAX]
            if kv not in out:
                out.append(kv)
    return out


def taxon_ancestors(path: str) -> list[str]:
    """'A/B/C' -> ['A', 'A/B', 'A/B/C']"""
    parts = path.split("/")
    return ["/".join(parts[:i]) for i in range(1, len(parts) + 1)]


# ------------------------- Calculo desde el grafo -------------------------
def _graph_filter(source: str, source_type: str) -> tuple[dict, str | None]:
    """Fuente de grafo de un chunk y su repo. Un fichero: 'file:<nombre>'. Un chunk de GitHub ('owner/repo/ruta'):
    todo el repo ('github:owner/repo' y 'github:owner/repo/<ruta>')."""
    if source_type == "github" and source.count("/") >= 1:
        repo = "/".join(source.split("/")[:2])
        return {"attributes.sources": {"$regex": f"^github:{re.escape(repo)}(/|$)"}}, repo
    return {"attributes.sources": f"file:{source}"}, None


def compute_for_source(source: str, source_type: str, defs: list[FacetDef] | None = None) -> dict:
    """Facetas de una fuente: {faceta: valor | [valores]}. Una consulta al grafo + las reglas de cada faceta."""
    defs = defs if defs is not None else get_defs(enabled_only=True)
    flt, repo = _graph_filter(source, source_type)
    ents = list(db.coll(config.COLL_GRAPH).find(flt, {"type": 1, "taxon": 1}))
    out: dict = {}
    for d in defs:
        r, vals = d.rule, []
        if r.kind == "entity_ids":
            vals = [e["_id"] for e in ents if not r.types or e.get("type") in r.types]
        elif r.kind == "entity_types":
            vals = sorted({e["type"] for e in ents if e.get("type") and (not r.types or e["type"] in r.types)})
        elif r.kind == "taxon":
            vals = sorted({a for e in ents if e.get("taxon") for a in taxon_ancestors(e["taxon"])})
        elif r.kind == "repo":
            vals = [repo] if repo else []
        elif r.kind == "constant":
            vals = [r.value] if r.value is not None else []
        elif r.kind == "metadata" and r.field:
            one = db.coll(config.COLL_AUTO).find_one({"metadata.source": source}, {f"metadata.{r.field}": 1}) or {}
            v = one.get("metadata", {}).get(r.field)
            vals = [v] if v is not None else []
        vals = list(dict.fromkeys(vals))
        if vals:
            out[d.id] = vals if len(vals) > 1 else vals[0]
    return out


def split_by_index(facets: dict, defs: list[FacetDef]) -> tuple[dict, list[str]]:
    """Reparte lo calculado: search_facets (solo facetas con bm25) y search_facets_kv (solo las con vector)."""
    by_id = {d.id: d for d in defs}
    bm = {k: v for k, v in facets.items() if by_id.get(k) and by_id[k].bm25}
    kv = to_kv({k: v for k, v in facets.items() if by_id.get(k) and by_id[k].vector})
    return bm, kv


def write_for_source(source: str, source_type: str, defs: list[FacetDef] | None = None) -> dict:
    """Escribe las facetas en TODOS los chunks de esa fuente (las 3 colecciones). No toca ningun indice."""
    defs = defs if defs is not None else get_defs(enabled_only=True)
    bm, kv = split_by_index(compute_for_source(source, source_type, defs), defs)
    n = 0
    for name in CHUNK_COLLECTIONS:
        n += db.coll(name).update_many({"metadata.source": source},
                                       {"$set": {config.SEARCH_FACETS: bm, config.SEARCH_FACETS_KV: kv}}).modified_count
    return {"source": source, "chunks": n, "facets": bm, "kv": kv}


def backfill(defs: list[FacetDef] | None = None, log=None) -> dict:
    """Recalcula las facetas de TODAS las fuentes (tras activar una ontologia o editar facetas)."""
    log = log or (lambda m: None)
    defs = defs if defs is not None else get_defs(enabled_only=True)
    sources: dict[str, str] = {}
    for name in CHUNK_COLLECTIONS:
        for r in db.coll(name).aggregate([{"$group": {"_id": {"s": "$metadata.source", "t": "$metadata.source_type"}}}]):
            if r["_id"].get("s"):
                sources[r["_id"]["s"]] = r["_id"].get("t") or "file"
    total = chunks = 0
    log(f"Recalculando facetas de {len(sources)} fuentes ({len(defs)} facetas activas)…")
    for i, (s, t) in enumerate(sorted(sources.items()), 1):
        res = write_for_source(s, t, defs)
        total += 1
        chunks += res["chunks"]
        if i % 10 == 0 or i == len(sources):
            log(f"  {i}/{len(sources)} fuentes · {chunks} chunks")
    return {"sources": total, "chunks": chunks}


def clear_facet(facet_id: str) -> int:
    """Quita una faceta de todos los chunks (al borrarla). Usa $unset y $pull: tampoco toca indices."""
    n = 0
    for name in CHUNK_COLLECTIONS:
        n += db.coll(name).update_many({}, [{"$set": {
            config.SEARCH_FACETS: {"$arrayToObject": {"$filter": {
                "input": {"$objectToArray": {"$ifNull": [f"${config.SEARCH_FACETS}", {}]}},
                "cond": {"$ne": ["$$this.k", facet_id]}}}},
            config.SEARCH_FACETS_KV: {"$filter": {
                "input": {"$ifNull": [f"${config.SEARCH_FACETS_KV}", []]},
                "cond": {"$not": [{"$regexMatch": {"input": "$$this", "regex": f"^{re.escape(facet_id)}="}}]}}}}}]).modified_count
    return n


# ------------------------- Facetas ELEGIDAS por el usuario en el chat -------------------------
def values_for_user(user_id: str, limit: int = 1000) -> dict:
    """Valores disponibles por faceta activa (con cuantos trozos los tienen), solo de lo que ese usuario puede ver.
    Se leen de search_facets: una sola agregacion por coleccion, sin tocar ningun indice."""
    defs = {d.id: d for d in get_defs(enabled_only=True) if d.bm25}
    counts: dict[str, dict] = {k: {} for k in defs}
    vis = {"$or": [{"metadata.visibility": "public"}, {"metadata.owner": user_id}]}
    for cname in CHUNK_COLLECTIONS:
        pipe = [{"$match": {"$and": [vis, {config.SEARCH_FACETS: {"$exists": True}}]}},
                {"$project": {"f": {"$objectToArray": f"${config.SEARCH_FACETS}"}}}, {"$unwind": "$f"},
                {"$match": {"f.k": {"$in": list(defs)}}},
                {"$unwind": {"path": "$f.v", "preserveNullAndEmptyArrays": True}},   # valor simple o lista
                {"$group": {"_id": {"k": "$f.k", "v": "$f.v"}, "n": {"$sum": 1}}}]
        for r in db.coll(cname).aggregate(pipe):
            v = r["_id"].get("v")
            if v is not None and v != "":
                counts[r["_id"]["k"]][v] = counts[r["_id"]["k"]].get(v, 0) + r["n"]
    return {k: {"label": defs[k].label or k,
                "values": [{"value": v, "chunks": n} for v, n in sorted(c.items(), key=lambda x: (-x[1], str(x[0])))[:limit]]}
            for k, c in counts.items() if c}


def manual_filter(selected: dict, defs: list[FacetDef] | None = None) -> dict | None:
    """Filtro elegido por el usuario: {faceta: [valores]}. OR entre los valores de una faceta y AND entre facetas
    (cada faceta elegida restringe). Devuelve el mismo formato que query_filter, o None si no hay seleccion."""
    defs = {d.id: d for d in (defs if defs is not None else get_defs(enabled_only=True))}
    values = {k: [v for v in (vals if isinstance(vals, list) else [vals]) if v not in (None, "")]
              for k, vals in (selected or {}).items() if k in defs}
    values = {k: v[:config.FACET_MAX_VALUES] for k, v in values.items() if v}
    if not values:
        return None
    groups = [to_kv({k: v}) for k, v in values.items() if defs[k].vector]
    return {"values": values, "bm25": [(k, v) for k, v in values.items() if defs[k].bm25], "kv_groups": groups,
            "kv": [x for g in groups for x in g], "count": sum(len(v) for v in values.values()), "and": True, "manual": True}


# ------------------------- Valores de filtro para una consulta -------------------------
def query_filter(entities: list[dict], start: list[str], defs: list[FacetDef] | None = None,
                 max_values: int | None = None) -> dict:
    """Facetas de la CONSULTA: los valores que alcanzo el $graphLookup. Las entidades de partida van primero.
    -> {"values": {faceta: [valores]}, "bm25": [(faceta, [valores])], "kv": ["faceta=valor"], "count": n}"""
    defs = defs if defs is not None else get_defs(enabled_only=True)
    cap = max_values or config.FACET_MAX_VALUES
    ordered = sorted(entities, key=lambda e: (e["_id"] not in start, e["_id"]))
    values: dict[str, list] = {}
    for d in defs:
        r, vals = d.rule, []
        if r.kind == "entity_ids":
            vals = [e["_id"] for e in ordered if not r.types or e.get("type") in r.types]
        elif r.kind == "entity_types":
            vals = [e["type"] for e in ordered if e.get("type") and (not r.types or e["type"] in r.types)]
        elif r.kind == "taxon":
            vals = [e["taxon"] for e in ordered if e.get("taxon")]
        elif r.kind == "repo":
            vals = [e["_id"] for e in ordered if e.get("type") == "Repository" and e["_id"].count("/") == 1]
        vals = list(dict.fromkeys(vals))
        if vals:
            values[d.id] = vals
    bm = [(k, v) for k, v in values.items() if next(d for d in defs if d.id == k).bm25]
    kv_src = {k: v for k, v in values.items() if next(d for d in defs if d.id == k).vector}
    kv = to_kv(kv_src)[:cap]
    bm = [(k, v[:cap]) for k, v in bm]
    return {"values": values, "bm25": bm, "kv": kv, "count": len(kv)}
