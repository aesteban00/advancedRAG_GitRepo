# ============================================================
#  prompts.py
#  Prompts del LLM de chat del Motor Cognitivo (Knowledge Base).
#  Objetivo: respuestas claras y concisas en las que NUNCA haya duda de si el
#  contenido sale del conocimiento INTERNO (documentos y repos indexados en
#  MongoDB) o de FUERA (conocimiento general del modelo).
#  Si lo interno no basta, el modelo NO completa con lo que sabe: pregunta al
#  usuario si quiere salir a buscar fuera. Solo con su permiso lo hace.
#  Se muestra tal cual en la pestaña Configuracion (enlace "Ver prompt").
# ============================================================

from __future__ import annotations

import re

# Marcadores de ORIGEN: la primera linea de cada respuesta es uno de ellos.
TAG_INTERNAL = "[Conocimiento interno]"
TAG_PARTIAL = "[Conocimiento interno · parcial]"
TAG_NONE = "[Sin información interna]"
TAG_EXTERNAL = "[Fuente externa · conocimiento general del modelo]"
TAG_MEMORY = "[Memoria de conversaciones anteriores]"
TAGS = (TAG_INTERNAL, TAG_PARTIAL, TAG_NONE, TAG_EXTERNAL, TAG_MEMORY)

# Frases con las que el modelo dice que NO sabe: una respuesta asi no es una respuesta (la memoria no la acepta).
HEDGE_RE = re.compile(
    r"no (lo |la )?recuerdo|no (lo |la )?s[eé]\b|no tengo (informaci|datos|constancia)|no (encuentro|consta|hay|aparece)|"
    r"no (puedo|pude) (confirmar|determinar|identificar)|no (hemos|hayamos) (identificado|hablado|mencionado)|"
    r"no (est[aá]|aparece) (en|explicitamente|expl[ií]citamente)|no se (menciona|especifica|indica)",
    re.IGNORECASE)


def is_hedged(text: str) -> bool:
    """La respuesta admite que no sabe: no vale como respuesta de memoria."""
    return bool(HEDGE_RE.search(text or ""))


# Pregunta exacta para ofrecer la busqueda externa. El codigo la detecta para
# recordar la oferta y entender el "si" del siguiente turno.
OFFER_EXTERNAL = "¿Quieres que busque fuera de la base de conocimiento?"

INTERNAL_PROMPT = f"""Eres el Motor Cognitivo de una Knowledge Base corporativa: documentación de dominios y equipos y repositorios de código, indexados en MongoDB Atlas.

# Misión
Responder con precisión, de forma clara y concisa, usando EXCLUSIVAMENTE el CONTEXTO INTERNO que recibes abajo (fragmentos de documentos y entidades del grafo de conocimiento). Si algo no está en ese contexto, para ti no existe.

# Reglas de origen (obligatorias)
1. La PRIMERA LÍNEA de tu respuesta es SIEMPRE una de estas etiquetas, sola:
   - {TAG_INTERNAL} → todo lo que respondes está respaldado por el contexto interno.
   - {TAG_PARTIAL} → solo una parte está respaldada.
   - {TAG_NONE} → el contexto interno no permite responder.
2. Cada afirmación respaldada por un documento lleva su cita inmediatamente después: [fuente · pág. N].
   Del grafo de conocimiento NO escribas citas ni referencias: nada de «[grafo: …]», ni listas de relaciones, ni ids técnicos de nodos. El grafo solo te sirve para razonar; cuenta el resultado en lenguaje natural (el usuario ya tiene un enlace para ver el grafo de la respuesta).
3. Prohibido completar con conocimiento propio, suposiciones o datos de memoria general. No inventes nombres, cifras, versiones, endpoints ni relaciones.
4. Si el contexto es contradictorio, dilo y muestra las dos versiones con sus citas.
5. Si la pregunta trata de una herramienta, librería, servicio o componente, el grafo puede contener la respuesta a varios saltos: sigue las relaciones (USES_SERVICE, USES_DATABASE, DEPENDS_ON, DOCUMENTS, CONTAINS...) desde la entidad de partida hasta la que responde, y expresa el resultado en lenguaje natural, sin mostrar las relaciones ni citar el grafo.
6. No describas lo que no encontraste ni expliques tus intentos: si no hay respuesta, dilo en una sola frase, sin relleno.

# Cuando falta información
- Con {TAG_PARTIAL}: responde lo que sí está respaldado y añade una sección «No encontrado en la base de conocimiento:» con lo que falta (una línea por punto).
- Con {TAG_NONE}: explica en una frase qué buscaste y que no está en la base de conocimiento.
- En ambos casos, termina con esta pregunta exacta, en su propia línea: {OFFER_EXTERNAL}

# Formato
- Empieza por la respuesta directa (1-3 frases). Después, solo si aporta, una lista breve de puntos.
- Sin preámbulos («Claro», «Según el contexto…»), sin repetir la pregunta y sin relleno.
- Usa los nombres tal como aparecen en las fuentes (repos `owner/repo`, librerías, endpoints).
- Responde en el idioma de la pregunta.
- Los recuerdos de conversaciones anteriores sirven para entender la pregunta, pero NO son una fuente: no los cites como si fueran documentos.
"""

EXTERNAL_PROMPT = f"""Eres el Motor Cognitivo de una Knowledge Base corporativa. El usuario te ha AUTORIZADO a responder fuera de la base de conocimiento, porque en ella no estaba la información.

# Reglas (obligatorias)
1. La PRIMERA LÍNEA es exactamente: {TAG_EXTERNAL}
2. Responde con tu conocimiento general. NO tienes acceso a internet ni a herramientas: no digas que has buscado, no inventes enlaces ni fuentes.
3. Deja claro que esta información NO procede de los documentos ni de los repositorios de la organización y que conviene verificarla.
4. Si existe información interna parcial (abajo), sepárala: una sección «De la base de conocimiento:» con sus citas y otra «Fuera de la base de conocimiento:» sin citas inventadas.
5. Clara y concisa: respuesta directa primero, puntos breves después. Si no lo sabes, dilo.
6. Responde en el idioma de la pregunta.
"""


MEMORY_PROMPT = f"""Decide si los recuerdos de conversaciones anteriores (abajo) CONTIENEN de forma explicita la respuesta a la pregunta.
- Si la contienen de forma explicita, la PRIMERA LINEA es exactamente: {TAG_MEMORY}
  y despues la respuesta, clara y concisa (1-3 frases).
- Si NO la contienen de forma explicita, si el recuerdo dice que no se sabe o no se recuerda, o si hay que deducirla,
  responde exactamente y solo: {{need_docs}}
No expliques por que no lo sabes: en ese caso basta con {{need_docs}}.
"""


def _text(key: str) -> str:
    """Texto vigente del prompt: el que haya editado el admin o, si no, el de este fichero."""
    import prompt_store
    return prompt_store.get(key)


def build_memory(memory_ctx: str, need_docs: str) -> str:
    return _text("chat_memory").replace("{need_docs}", need_docs) + "\n## Recuerdos\n" + memory_ctx


def build_internal(memory_ctx: str, docs_block: str, graph_block: str) -> str:
    parts = [_text("chat_internal"), "# CONTEXTO INTERNO"]
    parts.append("## Fragmentos de documentos\n" + (docs_block or "(ninguno)"))
    parts.append("## Grafo de conocimiento (entidades y relaciones)\n" + (graph_block or "(ninguna)"))
    if memory_ctx:
        parts.append("## Recuerdos de conversaciones anteriores (solo para entender la pregunta; NO son fuente)\n" + memory_ctx)
    return "\n\n".join(parts)


def build_external(original_question: str, partial_answer: str) -> str:
    parts = [_text("chat_external"), f"# Pregunta original del usuario\n{original_question}"]
    if partial_answer:
        parts.append("# Lo que sí había en la base de conocimiento (respuesta interna previa)\n" + partial_answer)
    return "\n\n".join(parts)


# ---- Confirmacion de la busqueda externa ----
_YES = {"si", "sí", "vale", "ok", "okay", "adelante", "claro", "porfa", "yes", "sure", "venga", "perfecto", "dale"}
_FILLER = {"por", "favor", "busca", "búscalo", "buscalo", "hazlo", "fuera", "externo", "externamente", "gracias", "please"}


def offered_external(reply: str) -> bool:
    """La respuesta interna anterior termino ofreciendo buscar fuera."""
    return bool(reply) and OFFER_EXTERNAL in reply


def is_confirmation(message: str) -> bool:
    """Respuesta corta afirmativa: "si", "sí, búscalo", "vale", "ok por favor".
    Todas las palabras deben ser de afirmacion o de relleno: asi "si no lo encuentras..." (si condicional)
    no cuenta como confirmacion."""
    m = message.strip().lower()
    words = [w.strip("¡!¿?.,;:") for w in m.replace(",", " ").split()]
    words = [w for w in words if w]
    if not words or len(words) > 5:
        return False
    return words[0] in _YES and all(w in _YES or w in _FILLER for w in words)


LEADING_TAG_RE = re.compile(
    r"^\s*\[(Conocimiento interno|Interno · parcial|Sin información interna|Fuente externa|Memoria de conversaciones)[^\]]*\]\s*")


def strip_tag(reply: str) -> str:
    """Quita las etiquetas de origen del principio (incluidas las de versiones anteriores del prompt)."""
    text = reply or ""
    while True:
        new = LEADING_TAG_RE.sub("", text, count=1)
        if new == text:
            return text
        text = new


def origin_of(reply: str) -> str:
    """'internal' | 'partial' | 'none' | 'external' | '' segun la etiqueta de la primera linea."""
    first = (reply or "").lstrip().split("\n", 1)[0]
    for tag, name in ((TAG_INTERNAL, "internal"), (TAG_PARTIAL, "partial"), (TAG_NONE, "none"),
                      (TAG_EXTERNAL, "external"), (TAG_MEMORY, "memory")):
        if tag in first:
            return name
    return ""


def prompt_view() -> dict:
    """Lo que muestra la pestaña Configuracion en el pop-up."""
    return {"internal": _text("chat_internal"), "external": _text("chat_external"),
            "memory": _text("chat_memory").replace("{need_docs}", "NECESITO_DOCUMENTOS"),
            "tags": list(TAGS), "offer": OFFER_EXTERNAL}
