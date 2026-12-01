"""Compara la busqueda SIN filtro frente a la busqueda FILTRADA por facetas del grafo.

Uso:  .venv/bin/python scripts/compare_retrieval.py "tu pregunta" [--user demo-user] [--top-k 8]

Para cada pregunta muestra los fragmentos de cada variante y cuantos coinciden. Sirve para ver si el filtro
del grafo concentra los resultados en lo que importa (o si cae al plan B). No escribe nada."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import facets          # noqa: E402
import graph_store     # noqa: E402
import settings        # noqa: E402
import vector_search   # noqa: E402


def _ids(res):
    return [(r.get("metadata", {}).get("source", "?"), r.get("metadata", {}).get("page")) for r in res]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("question")
    ap.add_argument("--user", default="demo-user")
    ap.add_argument("--top-k", type=int, default=8)
    a = ap.parse_args()
    s = settings.get()
    mode, depth = s["retrieval"]["search_mode"], s["retrieval"]["graph_depth"]

    g = graph_store.retrieve(a.question, depth)
    fq = facets.query_filter(g.get("entities", []), g.get("start", []))
    print(f"Entidades de partida: {g.get('start', [])}")
    print(f"Filtro de facetas: {fq['values'] or 'ninguno'}\n")

    base, _ = vector_search.search(a.question, a.user, a.top_k, mode)
    filt, _, info = vector_search.search_filtered(a.question, a.user, a.top_k, mode, fq)
    for title, res in (("SIN filtro", base), ("CON filtro" + (" (plan B: " + info["reason"] + ")" if info["fallback"] else ""), filt)):
        print(f"== {title}: {len(res)} fragmentos")
        for src, page in _ids(res):
            print(f"   {src}  p.{page}")
    common = set(_ids(base)) & set(_ids(filt))
    print(f"\nCoinciden {len(common)} de {len(base)} (sin filtro) y {len(filt)} (con filtro).")


if __name__ == "__main__":
    main()
