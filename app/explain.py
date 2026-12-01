# ============================================================
#  explain.py
#  Catalogo DINAMICO de la aplicacion para la pestaña Explicacion.
#  Cada paso muestra la llamada real a MongoDB que hace la app, construida con los
#  MISMOS constructores que usa el chat (vector_search.build_pipeline, graph_store.related_pipeline,
#  setup_indexes.*_definition, graph_store.make_entity...), con la configuracion ACTUAL
#  (estrategia, modelos, modo de busqueda, profundidad, usuario y pregunta).
#  Asi, lo que se copia a MongoDB Compass es exactamente lo que ejecuta la aplicacion.
# ============================================================

from __future__ import annotations

import os
import re
from datetime import datetime, timezone

import config
import db
import embeddings
import facets
import graph_store
import loaders
import ontology
import settings
import setup_indexes
import vector_search

COLL_BY_STRATEGY = {"auto_embed": config.COLL_AUTO, "voyage_context": config.COLL_CONTEXT,
                    "voyage_multimodal": config.COLL_MULTIMODAL}
INDEX_BY_STRATEGY = {"auto_embed": None, "voyage_context": config.VECTOR_INDEX_CONTEXT,
                     "voyage_multimodal": config.VECTOR_INDEX_MULTIMODAL}


def _step(id, lane, title, summary, kind, collection=None, code=None, note="", runnable=False):
    return {"id": id, "lane": lane, "title": title, "summary": summary, "kind": kind,
            "db": config.MONGODB_DB, "collection": collection, "code": code, "note": note, "runnable": runnable}


# Categoria de icono por paso (la muestra la pestaña Explicacion).
ICON_CATEGORIES = ["local/python", "atlas/insert", "atlas/autoembedding", "atlas/index", "atlas/update",
                   "atlas/agent_memory", "atlas/aggregate", "atlas/find", "LLM/update_grafo", "LLM/chat"]
STEP_ICON = {
    "ingest-load": "local/python",
    "ingest-store": "atlas/insert",
    "ingest-index": "atlas/index",
    "ingest-graph-llm": "LLM/update_grafo",
    "ingest-github": "atlas/update",
    "query-memory": "atlas/agent_memory",
    "query-search": "atlas/aggregate",
    "query-graph-entities": "atlas/find",
    "query-graph-traverse": "atlas/aggregate",
    "query-graph-incoming": "atlas/find",
    "ingest-ontology": "atlas/update",
    "ingest-facets": "atlas/update",
    "query-facets": "atlas/aggregate",
    "query-answer": "LLM/chat",
    "query-record": "atlas/insert",
}
# Si un paso no esta en STEP_ICON: por el tipo de llamada (kind).
KIND_ICON = {"local": "local/python", "insert": "atlas/insert", "atlas": "atlas/autoembedding",
             "createSearchIndex": "atlas/index", "update": "atlas/update", "agent": "atlas/agent_memory",
             "aggregate": "atlas/aggregate", "find": "atlas/find", "llm": "LLM/chat"}

# Script(s) donde se implementa cada paso (los que se muestran en el panel de detalle).
STEP_FILES = {
    "ingest-load": ["app/loaders.py"],
    "ingest-store": ["app/ingest.py"],
    "ingest-embed": ["app/ingest.py", "app/embeddings.py"],
    "ingest-index": ["app/setup_indexes.py"],
    "ingest-graph-llm": ["app/graph_store.py"],
    "ingest-github": ["app/github_ingest.py"],
    "query-memory": ["app/memory.py"],
    "query-search": ["app/vector_search.py"],
    "query-graph-entities": ["app/graph_store.py"],
    "query-graph-traverse": ["app/graph_store.py"],
    "query-graph-incoming": ["app/graph_store.py"],
    "ingest-ontology": ["app/ontology.py"],
    "ingest-facets": ["app/facets.py", "app/ingest.py"],
    "query-facets": ["app/facets.py", "app/vector_search.py"],
    "query-answer": ["app/chat.py"],
    "query-record": ["app/flow_store.py"],
}

# Lineas que llaman a MongoDB: driver/pymongo, colecciones, operaciones, operadores $ y _id.
MONGO_RE = re.compile(
    r"db\.coll|get_db\(|\bCOLL_\w+|CHUNK_COLLECTIONS|MongoClient|pymongo|MongoDBGraphStore|UpdateOne|OperationFailure|"
    r"\.aggregate\(|\.find\(|find_one\(|\.find_one\(|insert_many|insert_one|update_one|update_many|update_search_index|"
    r"replace_one|delete_many|delete_one|count_documents|estimated_document_count|bulk_write|create_search_index|"
    r"create_index|list_search_indexes|list_collection_names|create_collection|\.distinct\(|\$[a-zA-Z]+|\b_id\b|ObjectId|"
    r"\.limit\(|\.sort\(")


# Lineas que llaman a Agent Engine Memory: SDK, sesiones, contexto, turnos, service account y la memoria de la app.
AM_RE = re.compile(
    r"agent_engine_sdk_memory|\bMemory\(|MemoryRequestContext|\.bind\(|build_context|record_turn|get_memory_context|"
    r"is_configured\(|TOKEN_URL|agentengine\.mongodb\.com|AGENTIC_MEMORY_|oauth/token|\bmemory\.")


def source_view(path: str) -> dict:
    """Codigo de un script de app/ con cada linea marcada si llama a MongoDB. Solo ficheros de app/*.py."""
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    allowed = {f"app/{n}" for n in os.listdir(os.path.join(root, "app")) if n.endswith(".py")}
    if path not in allowed:
        raise ValueError("Fichero no permitido.")
    with open(os.path.join(root, path), encoding="utf-8") as f:
        lines = f.read().splitlines()
    # Los comentarios se muestran en gris aunque mencionen operadores (p. ej. "$vectorSearch" en una nota).
    out = []
    for i, t in enumerate(lines, 1):
        code = not t.lstrip().startswith("#")
        out.append({"n": i, "text": t, "mongo": bool(MONGO_RE.search(t)) and code,
                    "memory": bool(AM_RE.search(t)) and code})
    return {"path": path, "mongo_lines": sum(1 for x in out if x["mongo"]),
            "memory_lines": sum(1 for x in out if x["memory"]), "lines": out}


def _status(user_id: str) -> dict:
    s = settings.get()
    counts, idx = {}, []
    try:
        counts = vector_search.counts() | {"entidades": graph_store.count()}
        idx = setup_indexes.index_status()
    except Exception as exc:
        counts = {"error": str(exc)}
    return {"db": config.MONGODB_DB, "strategy": s["ingest"]["strategy"],
            "embedding": s["embedding"][s["ingest"]["strategy"]], "chunk": [s["ingest"]["chunk_size"], s["ingest"]["chunk_overlap"]],
            "retrieval": s["retrieval"]["mode"], "search_mode": s["retrieval"]["search_mode"],
            "top_k": s["retrieval"]["top_k"], "graph_depth": s["retrieval"]["graph_depth"],
            "chat_model": settings.llm("chat")["model"], "user": user_id, "counts": counts, "indexes": idx}


def _sample_chunk(strategy: str, model: str, user_id: str) -> dict:
    doc = {"text": "Plan de Pensiones de Empleo ... (fragmento de ejemplo)",
           "metadata": {"source": "documento.pdf", "source_type": "file", "page": 1, "chunk_index": 0,
                        "model": model, "strategy": strategy, "owner": user_id, "visibility": "public"}}
    if strategy != "auto_embed":
        doc = {**doc, "embedding": "[ vector de 1024 números ]"}   # lo genera la app con Voyage
    return doc


def _example_entity(user_id: str) -> dict | None:
    """Una entidad REAL de tu grafo (la mas conectada), para que los ejemplos sean reales."""
    rows = graph_store.overview(None)
    return rows[0] if rows else None


def catalog(user_id: str, question: str, selected_facets: dict | None = None) -> dict:
    s = settings.get()
    strategy = s["ingest"]["strategy"]
    model = s["embedding"][strategy]
    coll = COLL_BY_STRATEGY[strategy]
    mode = s["retrieval"]["search_mode"]
    depth = s["retrieval"]["graph_depth"]
    top_k = s["retrieval"]["top_k"]
    question = (question or "").strip() or "límites de aportaciones"
    ingest: list[dict] = []
    query: list[dict] = []

    # ---------------- INGESTA (mitad superior) ----------------
    size, ov = (s["ingest"]["chunk_size"], s["ingest"]["chunk_overlap"]) if strategy == "auto_embed" \
        else (config.FIXED_CHUNK_SIZE, config.FIXED_CHUNK_OVERLAP)
    ingest.append(_step("ingest-load", "ingest", "1 · Leer y trocear",
        f"PDF/MD/TXT → páginas → trozos de {size} caracteres con solape de {ov}. Sin llamadas a MongoDB.",
        "local", note="loaders.py: pypdf extrae texto e imágenes por página; el troceo no corta palabras."))
    ingest.append(_step("ingest-store", "ingest", f"2 · Guardar en {coll}",
        "Cada trozo se guarda como un documento con su texto y sus metadatos (fuente, página, propietario, visibilidad, modelo).",
        "insert", coll, code=_sample_chunk(strategy, model, user_id),
        note="Se inserta desde la app (insertMany). En Compass: Insert Document para ver la forma del documento."))
    if strategy == "auto_embed":
        ingest.append(_step("ingest-embed", "ingest", "3 · Vectores automáticos (Atlas)",
            f"Atlas genera el vector con {model} (Voyage) y lo guarda en __mdb_internal. La app NO llama a ningún modelo.",
            "atlas", coll, note="Ventaja MongoDB: autoEmbed. Cambiar de modelo = crear otro índice; Atlas re-embebe solo."))
    else:
        ingest.append(_step("ingest-embed", "ingest", "3 · Vectores con Voyage",
            f"La app llama a {model} (Voyage AI) y guarda el vector en el campo embedding del mismo documento.",
            "local", coll, note="voyage-context: los trozos del documento se embeben juntos para tener contexto global."))

    defs = [{"collection": coll, "name": setup_indexes.auto_index_name(model) if strategy == "auto_embed" else INDEX_BY_STRATEGY[strategy],
             "type": "vectorSearch",
             "definition": setup_indexes.auto_embed_definition(model) if strategy == "auto_embed" else setup_indexes.vector_definition()},
            {"collection": coll, "name": config.TEXT_INDEX, "type": "search", "definition": setup_indexes.text_definition()}]
    ingest.append(_step("ingest-index", "ingest", "4 · Índices de búsqueda",
        "Dos índices por colección: el vectorial (o autoEmbed) y el de texto BM25 (Atlas Search). Se crean solos al arrancar.",
        "createSearchIndex", coll, code=defs,
        note="Compass: Indexes → Search Indexes → Create (JSON). Los índices autoEmbed no se editan: se crea uno nuevo."))
    ent = _example_entity(user_id)
    ingest.append(_step("ingest-graph-llm", "ingest", "5 · Grafo desde documentos (LLM)",
        "El LLM de grafo extrae entidades y relaciones de cada trozo. Cada entidad guarda la fuente de la que sale.",
        "update", config.COLL_GRAPH,
        code={"filter": {"_id": ent["_id"] if ent else "<entidad>"}, "upsert": True,
              "update": {"$setOnInsert": {"type": ent.get("type", "?") if ent else "<tipo>"},
                         "$addToSet": {"attributes.sources": "file:documento.pdf"},
                         "$push": {"relationships.target_ids": {"$each": ["<destino>"]},
                                   "relationships.types": {"$each": ["<TIPO_RELACION>"]}}}},
        note="Upsert sin duplicar: $addToSet para atributos y fuentes, $push para relaciones (listas paralelas)."))
    ingest.append(_step("ingest-ontology", "ingest", "5b · Ontología: $jsonSchema en el grafo",
        "La ontología activa limita los tipos que el LLM puede crear (en el prompt) y MongoDB rechaza en la propia colección lo que no la cumpla.",
        "update", config.COLL_GRAPH, code={"collMod": config.COLL_GRAPH, "validator": {"$jsonSchema": ontology.to_json_schema(ontology.get_active())},
                                          "validationLevel": "moderate", "validationAction": "error"},
        note="Ventaja MongoDB: el esquema vive en la base de datos, no solo en el código. En Compass: Validation. Cambiarlo no reescribe datos."))
    ingest.append(_step("ingest-facets", "ingest", "5c · Facetas en cada trozo",
        "Tras construir el grafo, cada trozo recibe campos de filtro (entidades, repo…) calculados desde el grafo de su fuente. Los índices NO cambian.",
        "update", coll, code={"filter": {"metadata.source": "documento.pdf"},
                              "update": {"$set": {config.SEARCH_FACETS: {"entity": ["mongodb"], "repo": "mi-repo"},
                                                  config.SEARCH_FACETS_KV: ["entity=mongodb", "repo=mi-repo"]}}},
        note="Los índices declaran una vez search_facets (BM25, dynamic) y search_facets_kv (vector, filter). Una faceta nueva solo escribe valores."))
    repo = db.coll(config.COLL_GRAPH).find_one({"type": "Repository", "attributes.sources": {"$regex": "^github:"}},
                                               {"relationships": 0})
    ingest.append(_step("ingest-github", "ingest", "6 · Repos de GitHub (determinista)",
        "Sin LLM: librerías, endpoints, funciones y CODEOWNERS se convierten en nodos y relaciones. Así es un repo ya ingerido (sin relaciones, para acortar).",
        "update", config.COLL_GRAPH, code=repo or None,
        note="Ejemplo real de un nodo Repository de tu grafo."))

    # ---------------- CONSULTA Y RECUPERACION (mitad inferior) ----------------
    query.append(_step("query-memory", "query", "1 · Memoria (Agent Engine)",
        "Antes de responder se recuperan recuerdos de conversaciones anteriores (corta, episódica y semántica).",
        "agent", note="Lo gestiona el servicio de memoria de Agent Engine, que usa colecciones de tu mismo cluster. No es una llamada directa de la app."))

    vec_base = None
    if mode != "bm25":
        if strategy == "auto_embed":
            vec_base = {"index": setup_indexes.auto_index_name(model), "path": "text", "query": {"text": question}}
        else:
            qmodel = s["embedding"][strategy]
            qvec = (embeddings.embed_context([question], qmodel, "query")[0] if strategy == "voyage_context"
                    else embeddings.embed_multimodal([question], qmodel, "query"))
            vec_base = {"index": INDEX_BY_STRATEGY[strategy], "path": "embedding", "queryVector": qvec}
    pipeline = vector_search.build_pipeline(coll, question, user_id, top_k, mode, model, vec_base)
    title = {"hybrid": "2 · Búsqueda híbrida ($rankFusion)", "vector": "2 · Búsqueda vectorial", "bm25": "2 · Búsqueda BM25 ($search)"}[mode]
    query.append(_step("query-search", "query", title,
        f"Pregunta: «{question}». Modo {mode}; después $rerank y los {top_k} mejores. Filtro: tu usuario y el modelo {model}.",
        "aggregate", coll, code=pipeline, runnable=True,
        note="Compass: Aggregations → elige la colección → pega este array de etapas. Requiere los índices READY."))

    ent_name = ent["_id"] if ent else "<nombre de entidad>"
    query.append(_step("query-graph-entities", "query", "3 · Entidades de la pregunta (LLM)",
        "El LLM de grafo extrae nombres de entidad de la pregunta y los resuelve contra _id en MongoDB.",
        "find", config.COLL_GRAPH,
        code={"_id": {"$regex": f"^{ent_name}$", "$options": "i"}},
        note="Filtro de Find en Compass. Primero coincidencia exacta y, si no, parcial (ver graph_store._resolve)."))
    start = [ent["_id"]] if ent else ["<id de entidad>"]
    query.append(_step("query-graph-traverse", "query", f"4 · Recorrido del grafo ($graphLookup, {depth} saltos)",
        "Desde las entidades encontradas, MongoDB recorre todo lo alcanzable hasta la profundidad configurada, en una sola consulta.",
        "aggregate", config.COLL_GRAPH, code=graph_store.related_pipeline(start, depth), runnable=bool(ent),
        note=f"Ejemplo con la entidad «{ent_name}». En la app el punto de partida sale del paso 3. «Profundidad del grafo» = maxDepth."))
    query.append(_step("query-graph-incoming", "query", "5 · Relaciones entrantes",
        "Quién apunta a la entidad (\"¿quién usa X?\"). Lo resuelve el índice multikey sobre relationships.target_ids.",
        "find", config.COLL_GRAPH, code={"relationships.target_ids": {"$in": start}},
        note="Filtro de Find en Compass; limitado a 50 resultados en la app."))
    ent_id = ent["_id"] if ent else "<entidad>"
    manual = facets.manual_filter(selected_facets) if selected_facets else None
    if manual:      # facetas elegidas bajo la caja del chat: el pipeline lleva exactamente ese filtro
        shown = " · ".join(f"{k}: {', '.join(map(str, v))}" for k, v in manual["values"].items())
        f_title, f_run = "5b · Búsqueda filtrada por facetas (elegidas en el chat)", True
        f_sum = (f"Filtro del usuario → {shown}. OR entre los valores de una faceta y AND entre facetas; "
                 "no hay plan B: si no hay resultados, se respeta el filtro.")
        f_note = "Pipeline real con tu selección. Vectorial: search_facets_kv ($in por faceta); BM25: search_facets (un `in` por faceta)."
        sample = manual
    else:
        f_title, f_run = "5b · Búsqueda filtrada por facetas", False
        f_sum = ("Con graph_first, los valores alcanzados por el grafo (entidades, repos…) filtran la búsqueda vectorial y BM25. "
                 "Si hay pocos resultados, se repite sin filtro. Elige facetas bajo la caja del chat para verlas aquí.")
        f_note = "Es el pipeline del paso 2 con el filtro de facetas ya aplicado (ejemplo con la entidad de arriba). Vectorial: search_facets_kv; BM25: search_facets."
        sample = {"kv": [f"entity={ent_id}"], "bm25": [("entity", [ent_id])]}
    query.append(_step("query-facets", "query", f_title, f_sum, "aggregate", coll,
        code=vector_search.build_pipeline(coll, question, user_id, top_k, mode, model, vec_base, sample), runnable=f_run, note=f_note))
    query.append(_step("query-answer", "query", "6 · Respuesta del LLM de chat",
        "Se envían memoria, fragmentos (con su fuente) y entidades al LLM de chat, que responde citando fuentes.",
        "llm", note=f"Modelo: {settings.llm('chat')['model']}. Sin llamadas a MongoDB."))
    query.append(_step("query-record", "query", "7 · Guardar el flujo",
        "Cada turno se guarda con sus pasos, tokens y los fragmentos recuperados, para reabrirlo después.",
        "insert", config.COLL_FLOWS,
        code={"user_id": user_id, "thread_id": "hilo-…", "question": question, "reply": "…",
              "steps": ["…"], "chunks": ["…"], "tokens": {"prompt": 0, "completion": 0, "total": 0},
              "created_at": datetime.now(timezone.utc).isoformat()},
        note="Insert desde la app. Sirve también para ver el historial en Compass."))

    for step in ingest + query:
        step["files"] = STEP_FILES.get(step["id"], [])
        step["icon"] = STEP_ICON.get(step["id"]) or KIND_ICON.get(step["kind"], "local/python")
    return {"status": _status(user_id), "question": question, "ingest": ingest, "query": query}
