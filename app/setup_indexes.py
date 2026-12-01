# ============================================================
#  setup_indexes.py
#  Crea colecciones e indices EN CODIGO (reproducible, sin tocar la UI de Atlas).
#   * idx_vector_context / idx_vector_multimodal: tipo "vector" (vectores de la app)
#   * idx_auto_<modelo>: tipo "autoEmbed" (Atlas genera los vectores)
#   * indices normales sobre el grafo (knowledge_graph)
# ============================================================

from __future__ import annotations

import config
import db
import settings

FILTER_FIELDS = [
    {"type": "filter", "path": "metadata.visibility"},
    {"type": "filter", "path": "metadata.owner"},
    {"type": "filter", "path": "metadata.model"},  # no mezclar vectores de modelos distintos
    # Facetas dinamicas (v3). Un $vectorSearch exige declarar cada campo filtrable, asi que las facetas se
    # codifican como un array de strings "clave=valor" en UN solo path. Añadir una faceta nueva NO cambia el indice.
    {"type": "filter", "path": config.SEARCH_FACETS_KV},
]


def vector_definition() -> dict:
    return {"fields": [{"type": "vector", "path": "embedding",
                        "numDimensions": config.VECTOR_DIMENSIONS, "similarity": "cosine"}, *FILTER_FIELDS]}


def auto_embed_definition(model: str) -> dict:
    # Ventaja MongoDB: no hay campo "embedding"; Atlas lee "text", llama a Voyage
    # y guarda/sincroniza los vectores el solo.
    return {"fields": [{"type": "autoEmbed", "modality": "text", "path": "text", "model": model},
                       *FILTER_FIELDS]}


def text_definition() -> dict:
    """Indice BM25 (Atlas Search) sobre el texto del chunk.
    Ventaja MongoDB: el MISMO documento tiene indice vectorial e indice de texto, sin copiar datos
    a un buscador aparte. `text` se indexa con el analizador estandar (terminos exactos: nombres,
    siglas, codigos) y con uno de espanol (`multi: es`: stemming y stopwords)."""
    return {"mappings": {"dynamic": False, "fields": {
        "text": {"type": "string", "analyzer": "lucene.standard",
                 "multi": {"es": {"type": "string", "analyzer": "lucene.spanish"}}},
        "metadata": {"type": "document", "fields": {
            "visibility": {"type": "token"}, "owner": {"type": "token"}, "model": {"type": "token"}}},
        # Facetas dinamicas (v3): cualquier subcampo nuevo de search_facets se indexa SOLO, sin tocar el indice.
        # El typeSet decide con que tipos se indexa dinamicamente: token (filtro exacto), number, boolean, date.
        config.SEARCH_FACETS: {"type": "document", "dynamic": {"typeSet": "filterFields"}}}},
        "typeSets": [{"name": "filterFields",
                      "types": [{"type": "token"}, {"type": "number"}, {"type": "boolean"}, {"type": "date"}]}]}


def auto_index_name(model: str) -> str:
    return config.AUTO_INDEX_PREFIX + model


def _only_filters_differ(old: dict, new: dict) -> bool:
    """En un indice autoEmbed solo se pueden añadir/quitar campos 'filter'; type y modality no se editan."""
    strip = lambda d: [f for f in d.get("fields", []) if f.get("type") != "filter"]
    return strip(old or {}) == strip(new)


def _create_if_missing(coll, name: str, definition: dict, editable: bool = True, index_type: str = "vectorSearch") -> None:
    """Idempotente. Un indice autoEmbed (editable=False) solo se actualiza si cambian sus campos filter."""
    existing = {i.get("name"): i for i in coll.list_search_indexes()}
    if name in existing:
        if existing[name].get("latestDefinition") != definition:
            if editable or _only_filters_differ(existing[name].get("latestDefinition"), definition):
                coll.update_search_index(name, definition)
                print(f"[setup] indice '{name}' actualizado.")
            else:
                print(f"[setup] AVISO '{name}' existe con otra definicion (autoEmbed no es editable).")
        else:
            print(f"[setup] indice '{name}' ya existe.")
        return
    coll.create_search_index({"name": name, "type": index_type, "definition": definition})
    print(f"[setup] indice '{name}' creado.")


def facets_ready(coll_name: str, vector_index: str) -> bool:
    """¿Se puede filtrar por facetas en esta coleccion? Los dos indices (vectorial y BM25) deben estar READY
    y su definicion incluir el campo de facetas (si siguen reconstruyendose, un filtro fallaria)."""
    try:
        idx = {i.get("name"): i for i in db.coll(coll_name).list_search_indexes()}
        v, t = idx.get(vector_index), idx.get(config.TEXT_INDEX)
        if not v or not t:
            return False
        vf = any(f.get("path") == config.SEARCH_FACETS_KV for f in (v.get("latestDefinition") or {}).get("fields", []))
        tf = config.SEARCH_FACETS in ((t.get("latestDefinition") or {}).get("mappings", {}).get("fields", {}))
        return bool(vf and tf and v.get("status") == "READY" and t.get("status") == "READY"
                    and v.get("queryable") and t.get("queryable"))
    except Exception:
        return False


def await_indexes(timeout: int = 600, poll: int = 10) -> dict:
    """Espera a que todos los indices de busqueda esten READY (tras reconstruirse). -> {nombre: estado}."""
    import time
    end = time.time() + timeout
    while True:
        st = {f"{c}/{i.get('name')}": i.get("status")
              for c in (config.COLL_AUTO, config.COLL_CONTEXT, config.COLL_MULTIMODAL)
              for i in db.coll(c).list_search_indexes()}
        if all(s == "READY" for s in st.values()) or time.time() > end:
            return st
        time.sleep(poll)


def _ensure_collection(database, name: str) -> None:
    if name not in database.list_collection_names():
        database.create_collection(name)
        print(f"[setup] coleccion '{name}' creada.")


def ensure_auto_index(model: str) -> str:
    """Un indice autoEmbed por modelo: cambiar de modelo = indice nuevo (Atlas re-embebe solo)."""
    name = auto_index_name(model)
    _create_if_missing(db.coll(config.COLL_AUTO), name, auto_embed_definition(model), editable=False)
    return name


def ensure_indexes() -> None:
    database = db.get_db()
    for n in (config.COLL_AUTO, config.COLL_CONTEXT, config.COLL_MULTIMODAL,
              config.COLL_GRAPH, config.COLL_FLOWS, config.COLL_SETTINGS, config.COLL_AUDIT):
        _ensure_collection(database, n)

    for coll_name, idx in ((config.COLL_CONTEXT, config.VECTOR_INDEX_CONTEXT),
                           (config.COLL_MULTIMODAL, config.VECTOR_INDEX_MULTIMODAL)):
        try:
            _create_if_missing(db.coll(coll_name), idx, vector_definition())
        except Exception as exc:
            print(f"[setup] AVISO {idx}: {exc}")
    # Indices BM25 ($search) en las tres colecciones de chunks.
    for coll_name in (config.COLL_AUTO, config.COLL_CONTEXT, config.COLL_MULTIMODAL):
        try:
            _create_if_missing(db.coll(coll_name), config.TEXT_INDEX, text_definition(), index_type="search")
        except Exception as exc:
            print(f"[setup] AVISO {config.TEXT_INDEX} en {coll_name}: {exc}")
    try:
        ensure_auto_index(settings.get()["embedding"]["auto_embed"])
    except Exception as exc:
        print(f"[setup] AVISO autoEmbed: {exc}")

    # Indices normales del grafo. $graphLookup conecta por _id (ya indexado);
    # el multikey sobre target_ids resuelve las aristas ENTRANTES ("quien usa X?").
    g = db.coll(config.COLL_GRAPH)
    g.create_index("type")
    g.create_index("relationships.target_ids")


def index_status() -> list[dict]:
    out = []
    for n in (config.COLL_AUTO, config.COLL_CONTEXT, config.COLL_MULTIMODAL):
        for i in db.coll(n).list_search_indexes():
            out.append({"collection": n, "name": i.get("name"), "type": i.get("type"),
                        "status": i.get("status"), "queryable": i.get("queryable")})
    return out
