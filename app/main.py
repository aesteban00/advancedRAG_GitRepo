# ============================================================
#  main.py
#  ------------------------------------------------------------------
#  Aplicacion FastAPI. Es el "punto de entrada" del servidor local.
#  Se lanza con:  uvicorn app.main:app --reload
#
#  Rutas:
#    GET  /            -> sirve la interfaz web (static/index.html)
#    POST /upload      -> recibe un PDF, lo procesa y lo indexa
#    POST /chat        -> recibe {message, thread_id} y responde
# ============================================================

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import Body, FastAPI, Header, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import json
import traceback

import chat
import config
import flow_store
import hmac
import os
import time
from datetime import datetime, timezone

import db
import facets
import jobs
import ontology
import prompts
import removal
import github_ingest
import graph_store
import graph_view
import ingest
import loaders
import memory
import settings
import setup_indexes
import vector_search


def _http_error(exc: Exception) -> HTTPException:
    """ValueError -> 400 (entrada invalida); el resto -> 500."""
    return HTTPException(400 if isinstance(exc, ValueError) else 500, str(exc))


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Al arrancar, aseguramos que existan los indices de Atlas Vector Search.
    try:
        setup_indexes.ensure_indexes()
    except Exception as exc:  # la app debe arrancar aunque Atlas falle
        print(f"[setup] ERROR creando indices: {exc}")
    yield


app = FastAPI(title="GraphRAG sobre documentos y repos (MongoDB Atlas)", lifespan=lifespan)

# Sirve los archivos estaticos (HTML/CSS/JS) en /static.
app.mount("/static", StaticFiles(directory="app/static"), name="static")

# Ruta raiz: devuelve la pagina web.
@app.get("/")
def index():
    return FileResponse("app/static/index.html")


# Ruta de configuracion: le dice a la UI que funciones estan disponibles.
def _actor(user_id: str, token: str | None) -> bool:
    """Devuelve si quien llama actua como administrador. El nombre "admin" esta RESERVADO: sin la
    contrasena correcta (cabecera X-Admin-Token) se rechaza, para que nadie se haga pasar por el."""
    if user_id != config.ADMIN_USER:
        return False
    if not config.ADMIN_TOKEN:
        raise HTTPException(403, "El modo administrador esta desactivado (falta ADMIN_TOKEN en el .env).")
    if not token or not hmac.compare_digest(token, config.ADMIN_TOKEN):
        time.sleep(0.5)   # frena los intentos por fuerza bruta
        raise HTTPException(403, "Contrasena de administrador incorrecta.")
    return True


class AdminLogin(BaseModel):
    token: str


@app.post("/admin/login")
def admin_login(req: AdminLogin):
    """Comprueba la contrasena de administrador (sin efectos). La UI la guarda solo en la sesion del navegador."""
    _actor(config.ADMIN_USER, req.token)
    return {"ok": True}


@app.get("/config")
def config_endpoint():
    return {"memory_available": memory.is_configured(), "admin_enabled": bool(config.ADMIN_TOKEN),
            "admin_user": config.ADMIN_USER}


# Esquema de la peticion del chat.
class ChatRequest(BaseModel):
    message: str
    thread_id: str = "default-thread"
    user_id: str = "demo-user"
    # Si la UI tiene la memoria desactivada, se envia use_memory=false.
    use_memory: bool = True
    # Facetas elegidas bajo la caja del chat: {faceta: [valores]}. Restringen la busqueda en documentos.
    facets: dict[str, list[str | int | float | bool]] = {}


@app.get("/facets/available")
def facets_available(user_id: str = "demo-user"):
    """Facetas activas y sus valores (con numero de trozos) para el selector del chat."""
    try:
        return facets.values_for_user(user_id)
    except Exception as exc:
        raise _http_error(exc)


@app.get("/users")
def users():
    """Usuarios conocidos (con datos) para el selector de la interfaz."""
    try:
        return vector_search.list_users()
    except Exception as exc:
        raise _http_error(exc)


@app.get("/prompt")
def chat_prompt():
    """Prompts del LLM de chat (para el pop-up de Configuracion)."""
    return prompts.prompt_view()


class PromptRequest(BaseModel):
    text: str
    user_id: str = "demo-user"


@app.get("/prompts")
def list_prompts(llm: str = ""):
    """Prompts vigentes de los LLM de chat y de grafo (para los pop-ups de Configuracion)."""
    import prompt_store
    return prompt_store.view(llm or None)


@app.put("/prompts/{key}")
def edit_prompt(key: str, req: PromptRequest, x_admin_token: str | None = Header(None)):
    """Edita un prompt (solo admin). Valida marcadores {…}; los avisos no bloquean."""
    import prompt_store
    _require_admin(req.user_id, x_admin_token)
    try:
        return {"ok": True, "warnings": prompt_store.save(key, req.text, req.user_id)}
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@app.delete("/prompts/{key}")
def reset_prompt(key: str, user_id: str = "demo-user", x_admin_token: str | None = Header(None)):
    """Vuelve al prompt por defecto del codigo (solo admin)."""
    import prompt_store
    _require_admin(user_id, x_admin_token)
    try:
        prompt_store.reset(key, user_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc))
    return {"ok": True}


# ====================== Ontologia, validacion del grafo y facetas (v3) ======================
def _require_admin(user_id: str, token: str | None) -> None:
    """Editar la ontologia o las facetas cambia como se construye y se filtra el conocimiento: solo el administrador."""
    if not _actor(user_id, token):
        raise HTTPException(403, "Solo el administrador puede hacerlo.")


def _graph_counts() -> dict:
    g = db.coll(config.COLL_GRAPH)
    return {"types": {r["_id"]: r["n"] for r in g.aggregate([{"$group": {"_id": "$type", "n": {"$sum": 1}}}])},
            "taxons": {(r["_id"] or "(sin taxon)"): r["n"] for r in g.aggregate([{"$group": {"_id": "$taxon", "n": {"$sum": 1}}}])},
            "relations": {r["_id"]: r["n"] for r in g.aggregate([
                {"$unwind": {"path": "$relationships.types", "preserveNullAndEmptyArrays": False}},
                {"$group": {"_id": "$relationships.types", "n": {"$sum": 1}}}])},
            "entities": g.estimated_document_count()}


@app.get("/ontology")
def get_ontology():
    try:
        o = ontology.get_active(use_cache=False)
        return {"active": o.model_dump(), "versions": ontology.list_versions(o.name), "counts": _graph_counts()}
    except Exception as exc:
        raise _http_error(exc)


@app.get("/ontology/version")
def get_ontology_version(id: str):
    try:
        return ontology.get_version(id).model_dump()
    except Exception as exc:
        raise _http_error(exc)


@app.post("/ontology/draft")
def save_ontology_draft(o: ontology.Ontology, user_id: str = "demo-user", x_admin_token: str | None = Header(None)):
    """Guarda una version en borrador. Pydantic valida el contenido (422 con el campo que falla)."""
    _require_admin(user_id, x_admin_token)
    try:
        return {"id": ontology.save_draft(o)}
    except Exception as exc:
        raise _http_error(exc)


class ActivateRequest(BaseModel):
    id: str
    user_id: str = "demo-user"


@app.post("/ontology/activate")
def activate_ontology(req: ActivateRequest, x_admin_token: str | None = Header(None)):
    """Activa una version: la anterior pasa a 'archived' (transaccion) y su $jsonSchema se aplica al grafo (collMod)."""
    _require_admin(req.user_id, x_admin_token)
    try:
        res = ontology.activate(req.id)
        graph_store.reset_store()
        return {"ok": True, **res}
    except Exception as exc:
        raise _http_error(exc)


@app.get("/ontology/json-schema")
def ontology_json_schema(id: str = ""):
    try:
        o = ontology.get_version(id) if id else ontology.get_active()
        # "validator" es EXACTAMENTE lo que se pega en Compass (Validation); tambien se indica donde.
        return {"database": config.MONGODB_DB, "collection": config.COLL_GRAPH,
                "validator": {"$jsonSchema": ontology.to_json_schema(o)}}
    except Exception as exc:
        raise _http_error(exc)


@app.get("/ontology/validate")
def validate_graph():
    """Informe de validacion del grafo contra la ontologia ACTIVA (agregaciones dentro de MongoDB)."""
    try:
        return ontology.validation_report(ontology.get_active(use_cache=False))
    except Exception as exc:
        raise _http_error(exc)


@app.post("/ontology/preview")
def preview_ontology(o: ontology.Ontology):
    """Antes de activar: que cambia respecto a la activa y cuantas entidades actuales dejarian de ser validas."""
    try:
        cur = ontology.get_active(use_cache=False)
        diff = lambda a, b: {"added": sorted(set(b) - set(a)), "removed": sorted(set(a) - set(b))}
        return {"diff": {"entity_types": diff([t.name for t in cur.entity_types], [t.name for t in o.entity_types]),
                         "relation_types": diff([r.name for r in cur.relation_types], [r.name for r in o.relation_types]),
                         "taxonomy": diff([n.path for n in cur.taxonomy], [n.path for n in o.taxonomy])},
                "report": ontology.validation_report(o)}
    except Exception as exc:
        raise _http_error(exc)


class FixesRequest(BaseModel):
    fixes: list[dict]
    user_id: str = "demo-user"


@app.post("/ontology/default-taxons")
def ontology_default_taxons(req: ActivateRequest, x_admin_token: str | None = Header(None)):
    """Pone el taxon por defecto de cada tipo a las entidades existentes que no tienen taxon."""
    _require_admin(req.user_id, x_admin_token)
    return {"updated": ontology.apply_default_taxons(actor=req.user_id)}


@app.post("/ontology/fixes")
def ontology_fixes(req: FixesRequest, x_admin_token: str | None = Header(None)):
    """Reparaciones explicitas (cambiar tipo, asignar taxon, quitar relacion, borrar entidad). Auditadas."""
    _require_admin(req.user_id, x_admin_token)
    if not 1 <= len(req.fixes) <= 200:
        raise HTTPException(400, "Indica entre 1 y 200 reparaciones.")
    return {"results": ontology.apply_fixes(req.fixes, actor=req.user_id)}


def _facet_usage(fid: str) -> int:
    return sum(db.coll(n).count_documents({f"{config.SEARCH_FACETS}.{fid}": {"$exists": True}}) for n in facets.CHUNK_COLLECTIONS)


@app.get("/facets")
def list_facets():
    """Definiciones de facetas y cuantos chunks tienen cada una. Cambiarlas NO toca ningun indice."""
    try:
        return {"facets": [{**d.model_dump(), "chunks": _facet_usage(d.id)} for d in facets.get_defs()],
                "kinds": ["entity_ids", "entity_types", "taxon", "repo", "metadata", "constant"]}
    except Exception as exc:
        raise _http_error(exc)


class FacetRequest(BaseModel):
    facet: facets.FacetDef
    user_id: str = "demo-user"


@app.post("/facets")
def save_facet(req: FacetRequest, x_admin_token: str | None = Header(None)):
    _require_admin(req.user_id, x_admin_token)
    facets.save_def(req.facet)          # solo escribe la definicion; los chunks se actualizan con 'Recalcular'
    return list_facets()


class ToggleRequest(BaseModel):
    id: str
    enabled: bool
    user_id: str = "demo-user"


@app.post("/facets/toggle")
def toggle_facet(req: ToggleRequest, x_admin_token: str | None = Header(None)):
    _require_admin(req.user_id, x_admin_token)
    d = next((x for x in facets.get_defs() if x.id == req.id), None)
    if not d:
        raise HTTPException(404, "Faceta no encontrada.")
    facets.save_def(d.model_copy(update={"enabled": req.enabled}))
    return list_facets()


@app.post("/facets/backfill")
def facets_backfill(user_id: str = "demo-user", x_admin_token: str | None = Header(None)):
    _require_admin(user_id, x_admin_token)
    return {"job_id": jobs.start("facets", jobs.run_facets_backfill)}


@app.delete("/facets/{facet_id}")
def delete_facet(facet_id: str, user_id: str = "demo-user", x_admin_token: str | None = Header(None)):
    _require_admin(user_id, x_admin_token)
    facets.delete_def(facet_id)
    return {"job_id": jobs.start("facets", jobs.run_facets_clear, facet_id)}


@app.get("/facets/preview")
def preview_facets(source: str, source_type: str = "file"):
    """Facetas que se calcularian para una fuente, sin escribir nada."""
    try:
        defs = facets.get_defs(enabled_only=True)
        calc = facets.compute_for_source(source, source_type, defs)
        bm, kv = facets.split_by_index(calc, defs)
        return {"search_facets": bm, "search_facets_kv": kv}
    except Exception as exc:
        raise _http_error(exc)


@app.get("/explain")
def explain_catalog(user_id: str = "demo-user", question: str = "", facets: str = ""):
    """Catalogo dinamico para la pestaña Explicacion: pasos de ingesta y consulta con su llamada real a MongoDB."""
    try:
        import explain
        import json as _json
        try:
            selected = _json.loads(facets) if facets else None      # facetas elegidas en el chat: {faceta: [valores]}
        except ValueError:
            raise HTTPException(400, "facets debe ser JSON.")
        return explain.catalog(user_id, question, selected if isinstance(selected, dict) else None)
    except Exception as exc:
        raise _http_error(exc)


@app.get("/diagrams/{name}")
def diagram(name: str):
    """Imagen de un esquema de arquitectura (PNG o JPEG). Solo los nombres de config.DIAGRAMS."""
    if name not in config.DIAGRAMS:
        raise HTTPException(404, "Esquema no disponible.")
    path = os.path.join(config.DIAGRAMS_DIR, name)
    if not os.path.exists(path):
        raise HTTPException(404, f"Falta el fichero {name} en interna/esquemas/.")
    media = "image/png" if name.endswith(".png") else "image/jpeg"
    return FileResponse(path, media_type=media)


@app.get("/explain/source")
def explain_source(path: str):
    """Codigo fuente de un script de app/ para el pop-up de la pestaña Explicacion (solo app/*.py)."""
    try:
        import explain
        return explain.source_view(path)
    except Exception as exc:
        raise _http_error(exc)


@app.get("/documents")
def list_documents(user_id: str = "demo-user"):
    """PDFs publicos + privados del usuario indicado."""
    return vector_search.list_documents(user_id)


def _check_visibility(v: str) -> None:
    if v not in ("public", "private"):
        raise HTTPException(400, "visibility debe ser public o private.")


@app.post("/ingest/files")
async def ingest_files(files: list[UploadFile] = File(...), user_id: str = Form("demo-user"),
                       visibility: str = Form("public"), x_admin_token: str | None = Header(None)):
    """Crea un trabajo en segundo plano y devuelve su job_id (progreso en GET /jobs/{id})."""
    _actor(user_id, x_admin_token)
    _check_visibility(visibility)
    if len(files) > 50:
        raise HTTPException(400, "Maximo 50 ficheros por peticion.")
    items, skipped = [], []
    for f in files:
        name = f.filename or ""
        if not name.lower().endswith(loaders.SUPPORTED_EXTENSIONS):
            if len(files) == 1:
                raise HTTPException(400, "Formato no soportado (usa .pdf, .md o .txt).")
            skipped.append(name)
            continue
        items.append((name, await f.read()))
    jid = jobs.start("files", jobs.run_files, items, user_id, visibility)
    return {"job_id": jid, "skipped": skipped}


class GithubRequest(BaseModel):
    urls: list[str]
    user_id: str = "demo-user"
    visibility: str = "public"


@app.post("/ingest/github")
def ingest_github(req: GithubRequest, x_admin_token: str | None = Header(None)):
    _actor(req.user_id, x_admin_token)
    _check_visibility(req.visibility)
    if not req.urls or len(req.urls) > 10:
        raise HTTPException(400, "Indica entre 1 y 10 URLs.")
    for url in req.urls:  # valida el formato antes de lanzar nada
        try:
            github_ingest.parse_repo_url(url)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
    jid = jobs.start("github", jobs.run_github, req.urls, req.user_id, req.visibility)
    return {"job_id": jid, "skipped": []}


class DeleteItem(BaseModel):
    kind: str          # "file" | "repo"
    source: str


class DeleteRequest(BaseModel):
    items: list[DeleteItem]
    user_id: str = "demo-user"


@app.post("/documents/delete")
def delete_documents(req: DeleteRequest, x_admin_token: str | None = Header(None)):
    """Elimina ficheros y repos (chunks + lo que solo ellos aportaron al grafo). Solo el propietario;
    el administrador (X-Admin-Token) tambien lo PUBLICO de cualquier usuario."""
    is_admin = _actor(req.user_id, x_admin_token)
    if not 1 <= len(req.items) <= 100:
        raise HTTPException(400, "Indica entre 1 y 100 elementos.")
    results = removal.delete_items([i.model_dump() for i in req.items], req.user_id, is_admin)
    try:  # auditoria en MongoDB: quien elimino que y cuando
        db.coll(config.COLL_AUDIT).insert_one({"at": datetime.now(timezone.utc), "actor": req.user_id, "admin": is_admin,
                                               "results": results})
    except Exception as exc:  # la auditoria no debe romper el borrado
        print(f"[aviso] no se pudo registrar la auditoria: {exc}")
    return {"results": results}


@app.get("/jobs/{job_id}")
def get_job(job_id: str):
    j = jobs.get(job_id)
    if not j:
        raise HTTPException(404, "Trabajo no encontrado (quiza el servidor se reinicio).")
    return j


def _settings_response() -> dict:
    return {**settings.public_view(), "options": {
        "strategies": config.STRATEGIES, "embedding_models": config.EMBEDDING_MODELS,
        "chunk_size_range": config.CHUNK_SIZE_RANGE,
        "fixed_chunk": [config.FIXED_CHUNK_SIZE, config.FIXED_CHUNK_OVERLAP]}}


@app.get("/settings")
def get_settings():
    return _settings_response()


@app.post("/settings")
def post_settings(patch: dict = Body(...)):
    """Guarda ajustes. llm_keys (API keys) solo se guardan en memoria del proceso."""
    keys = patch.pop("llm_keys", None) or {}
    before = settings.get()
    try:
        for role, k in keys.items():
            settings.set_api_key(role, k)
        new = settings.update(patch) if patch else before
        if new["embedding"]["auto_embed"] != before["embedding"]["auto_embed"]:
            setup_indexes.ensure_auto_index(new["embedding"]["auto_embed"])
    except Exception as exc:
        raise _http_error(exc)
    if "llm" in patch or keys:
        graph_store.reset_store()
    return _settings_response()


@app.get("/status")
def status():
    out: dict = {"indexes": [], "counts": {}}
    try:
        out["indexes"] = setup_indexes.index_status()
        out["counts"] = {**vector_search.counts(), "entities": graph_store.count()}
    except Exception as exc:
        out["error"] = str(exc)
    return out


@app.get("/graph")
def graph(entity: str = "", depth: int = 2, type: str = ""):
    """Sin entity: resumen (entidades mas conectadas, o de un tipo). depth=0: solo vecinos directos."""
    try:
        if entity:
            ents = graph_store.direct_neighbors(entity) if depth <= 0 else graph_store.neighborhood(entity, depth)
            return graph_view.subgraph_layout(ents, [entity])
        return graph_view.subgraph_layout(graph_store.overview(type or None))
    except Exception as exc:
        raise _http_error(exc)


@app.get("/graph/search")
def graph_search(q: str = ""):
    try:
        return graph_store.search(q)
    except Exception as exc:
        raise _http_error(exc)


@app.get("/graph/entity")
def graph_entity(id: str):
    try:
        return graph_store.entity_detail(id)
    except Exception as exc:
        raise _http_error(exc)


@app.get("/graph/path")
def graph_path(source: str, target: str):
    """Camino entre dos entidades, calculado con $graphLookup."""
    try:
        res = graph_store.find_path(source, target)
        if not res["path"]:
            return {"found": False, "path": [], "graph": {"nodes": [], "edges": []}}
        g = graph_view.subgraph_layout(graph_store.path_entities(res["path"]), res["path"], max_nodes=len(res["path"]) + 1)
        return {"found": True, **res, "graph": g}
    except Exception as exc:
        raise _http_error(exc)


@app.post("/chat")
def chat_endpoint(req: ChatRequest):
    """Recibe una pregunta y devuelve la respuesta del asistente."""
    try:
        respuesta, memory = chat.answer(req.message, req.thread_id, use_memory=req.use_memory, user_id=req.user_id)
    except Exception as exc:
        traceback.print_exc()  # muestra el error completo en la consola
        raise HTTPException(500, f"Error generando la respuesta: {exc}")
    return {"reply": respuesta, "memory": memory}


@app.post("/chat/stream")
def chat_stream(req: ChatRequest):
    """Igual que /chat pero emite el flujo paso a paso (NDJSON, una linea por evento).

    Al terminar guarda el flujo en la coleccion aparte (flow_store) y envia
    su id en el evento final, para poder consultarlo despues.
    """
    def events():
        steps: dict[str, dict] = {}  # ultimo estado de cada paso
        try:
            for ev in chat.answer_stream(req.message, req.thread_id, req.use_memory, req.user_id, req.facets):
                if ev["type"] == "step":
                    steps[ev["id"]] = ev
                elif ev["type"] == "result":
                    try:
                        ev["flow_id"] = flow_store.save_flow(
                            req.user_id, req.thread_id, req.message, list(steps.values()), ev
                        )
                    except Exception as exc:  # guardar el flujo no debe romper el chat
                        print(f"[aviso] No se pudo guardar el flujo: {exc}")
                yield json.dumps(ev, ensure_ascii=False) + "\n"
        except Exception as exc:
            traceback.print_exc()
            yield json.dumps({"type": "error", "message": str(exc)}, ensure_ascii=False) + "\n"

    return StreamingResponse(events(), media_type="application/x-ndjson")


@app.get("/flows/{flow_id}")
def get_flow(flow_id: str, user_id: str = "demo-user"):
    """Devuelve el flujo guardado de una pregunta (solo para su usuario)."""
    flow = flow_store.get_flow(flow_id, user_id)
    if not flow:
        raise HTTPException(404, "Flujo no encontrado.")
    return flow


@app.get("/threads")
def list_threads(user_id: str = "demo-user"):
    """Sesiones (hilos) del usuario para el historial del panel izquierdo."""
    return flow_store.list_threads(user_id)


@app.get("/threads/{thread_id}")
def get_thread(thread_id: str, user_id: str = "demo-user"):
    """Mensajes de una sesion (pregunta, respuesta y su flujo)."""
    return flow_store.get_thread(user_id, thread_id)
