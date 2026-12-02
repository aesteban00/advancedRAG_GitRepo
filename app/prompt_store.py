# ============================================================
#  prompt_store.py
#  Prompts de los dos LLM, EDITABLES por el administrador desde Configuracion.
#    LLM de chat : chat_internal, chat_external, chat_memory   (prompts.py)
#    LLM de grafo: graph_entity (documento -> entidades), graph_query (pregunta -> nombres)
#  Regla: si el admin no ha editado nada, vale el texto del CODIGO (prompts.py o la libreria de
#  MongoDB GraphRAG). Lo editado se guarda en MongoDB (coleccion app_prompts), junto al resto.
#  Ventaja MongoDB: el prompt es un documento mas; cambiarlo no requiere redesplegar.
# ============================================================

from __future__ import annotations

import hashlib
import time
from datetime import datetime, timezone

from langchain_core.prompts import PromptTemplate

import config
import db
import prompts

MAX_LEN = 30000
_cache: dict = {"t": 0.0, "docs": {}}


def _lib(name: str) -> str:
    """Texto de sistema del prompt por defecto de la libreria langchain-mongodb."""
    from langchain_mongodb.graphrag import prompts as lib
    return getattr(lib, name).messages[0].prompt.template


# key -> (titulo, texto por defecto, marcadores obligatorios, etiquetas esperadas, que LLM)
def _catalog() -> dict:
    return {
        "chat_internal": {"llm": "chat", "title": "1 · Respuesta con conocimiento interno (documentos y repos)",
                          "default": prompts.INTERNAL_PROMPT, "required": [],
                          "tags": [prompts.TAG_INTERNAL, prompts.TAG_PARTIAL, prompts.TAG_NONE, prompts.OFFER_EXTERNAL],
                          "hint": "El código detecta la etiqueta de la 1ª línea y la pregunta de oferta externa: no las quites."},
        "chat_external": {"llm": "chat", "title": "2 · Respuesta fuera de la base de conocimiento (solo si el usuario lo autoriza)",
                          "default": prompts.EXTERNAL_PROMPT, "required": [], "tags": [prompts.TAG_EXTERNAL],
                          "hint": "Se usa cuando el usuario responde «sí» a la oferta de buscar fuera."},
        "chat_memory": {"llm": "chat", "title": "3 · Respuesta solo con la memoria de conversaciones",
                        "default": prompts.MEMORY_PROMPT, "required": ["need_docs"], "tags": [prompts.TAG_MEMORY],
                        "hint": "Debe conservar el marcador {need_docs}: es lo que el modelo devuelve cuando la memoria no basta."},
        "graph_entity": {"llm": "graph", "title": "1 · Extraer entidades y relaciones de cada trozo de documento",
                         "default": _lib("entity_prompt"),
                         "required": ["allowed_entity_types", "allowed_relationship_types", "entity_schema", "entity_examples"], "tags": [],
                         "hint": "Plantilla con marcadores {…}. Las llaves literales (ejemplos JSON) van duplicadas: {{ }}. "
                                 "{entity_examples} contiene la ontología activa: no lo quites si quieres que gobierne el grafo."},
        "graph_query": {"llm": "graph", "title": "2 · Extraer entidades de la pregunta del usuario",
                        "default": _lib("query_prompt"), "required": ["allowed_entity_types", "entity_name_examples"], "tags": [],
                        "hint": "Se usa para localizar el punto de partida del recorrido del grafo."},
    }


def _overrides() -> dict:
    if time.time() - _cache["t"] > 3:
        try:
            _cache["docs"] = {d["_id"]: d for d in db.coll(config.COLL_PROMPTS).find({})}
        except Exception as exc:
            print(f"[aviso] No se pudieron leer los prompts: {exc}")
            _cache["docs"] = {}
        _cache["t"] = time.time()
    return _cache["docs"]


def get(key: str) -> str:
    """Texto vigente: el editado por el admin o el del codigo."""
    d = _overrides().get(key)
    return d["text"] if d and d.get("text") else _catalog()[key]["default"]


def overridden(key: str) -> bool:
    return bool((_overrides().get(key) or {}).get("text"))


def graph_signature() -> str:
    """Cambia cuando el admin edita un prompt del grafo: asi el store de MongoDBGraphStore se reconstruye."""
    return hashlib.md5("|".join(get(k) if overridden(k) else "-" for k in ("graph_entity", "graph_query")).encode()).hexdigest()[:10]


def graph_prompts() -> dict:
    """Prompts del grafo para MongoDBGraphStore: solo los editados (None = el de la libreria)."""
    from langchain_core.prompts import ChatPromptTemplate
    out = {}
    for key, arg in (("graph_entity", "entity_prompt"), ("graph_query", "query_prompt")):
        if overridden(key):
            out[arg] = ChatPromptTemplate.from_messages([("system", get(key)), ("human", "{input_document}")])
    return out


def validate(key: str, text: str) -> tuple[list[str], list[str]]:
    """-> (errores, avisos). Errores bloquean el guardado; avisos solo se muestran."""
    cat = _catalog().get(key)
    if not cat:
        return ["Prompt desconocido."], []
    text = text or ""
    errors, warns = [], []
    if not text.strip():
        errors.append("El prompt no puede estar vacío (usa «Restaurar por defecto»).")
    if len(text) > MAX_LEN:
        errors.append(f"Máximo {MAX_LEN} caracteres.")
    if errors:
        return errors, warns
    if cat["llm"] == "graph" or key == "chat_memory":
        try:
            found = set(PromptTemplate.from_template(text).input_variables)
        except Exception as exc:
            return [f"Plantilla no válida: {str(exc)[:160]} (las llaves literales se escriben {{{{ }}}})."], warns
        need = set(cat["required"])
        if need - found:
            errors.append("Faltan marcadores: " + ", ".join("{" + m + "}" for m in sorted(need - found)))
        if found - need and cat["llm"] == "graph":
            errors.append("Marcadores desconocidos: " + ", ".join("{" + m + "}" for m in sorted(found - need))
                          + " (las llaves literales se duplican: {{ }}).")
    for tag in cat["tags"]:
        if tag not in text:
            warns.append(f"No aparece «{tag}»: el código lo espera en este prompt.")
    return errors, warns


def save(key: str, text: str, actor: str) -> list[str]:
    errors, warns = validate(key, text)
    if errors:
        raise ValueError(" ".join(errors))
    now = datetime.now(timezone.utc)
    db.coll(config.COLL_PROMPTS).update_one(
        {"_id": key}, {"$set": {"text": text, "updated_by": actor, "updated_at": now},
                       "$inc": {"version": 1}}, upsert=True)
    _after(key, actor, "edit")
    return warns


def reset(key: str, actor: str) -> None:
    if key not in _catalog():
        raise ValueError("Prompt desconocido.")
    db.coll(config.COLL_PROMPTS).delete_one({"_id": key})
    _after(key, actor, "reset")


def _after(key: str, actor: str, action: str) -> None:
    _cache["t"] = 0.0
    if key.startswith("graph_"):
        import graph_store
        graph_store.reset_store()
    try:
        db.coll(config.COLL_AUDIT).insert_one({"at": datetime.now(timezone.utc), "actor": actor, "admin": True,
                                               "kind": "prompt_" + action, "prompt": key})
    except Exception as exc:
        print(f"[aviso] auditoria de prompts: {exc}")


def view(llm: str | None = None) -> dict:
    """Para el pop-up: cada prompt con su texto vigente, el del codigo y si esta editado."""
    out = []
    for key, c in _catalog().items():
        if llm and c["llm"] != llm:
            continue
        d = _overrides().get(key) or {}
        out.append({"key": key, "llm": c["llm"], "title": c["title"], "text": get(key), "default": c["default"],
                    "overridden": overridden(key), "hint": c["hint"], "updated_by": d.get("updated_by"),
                    "updated_at": d["updated_at"].isoformat() if d.get("updated_at") else None})
    return {"prompts": out, "tags": list(prompts.TAGS), "offer": prompts.OFFER_EXTERNAL}
