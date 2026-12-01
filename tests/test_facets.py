import pytest
from pydantic import ValidationError

import config
import facets
import setup_indexes
import vector_search as vs


def test_to_kv_normaliza_y_no_duplica():
    assert facets.to_kv({"entity": ["MongoDB Atlas", "mongodb  atlas"], "priority": 2, "ok": True, "x": None, "y": ""}) == \
        ["entity=mongodb atlas", "priority=2", "ok=true"]
    assert len(facets.to_kv({"e": ["x" * 500]})[0]) == facets.KV_MAX


def test_taxon_y_definiciones():
    assert facets.taxon_ancestors("A/B/C") == ["A", "A/B", "A/B/C"]
    with pytest.raises(ValidationError):
        facets.FacetDef(id="search_facets", rule=facets.FacetRule(kind="repo"))   # nombre reservado
    with pytest.raises(ValidationError):
        facets.FacetDef(id="Mal Nombre", rule=facets.FacetRule(kind="repo"))
    assert {d.id for d in facets.DEFAULT_FACETS} == {"entity", "repo", "type", "taxon"}


def test_split_por_indice():
    defs = [facets.FacetDef(id="a", rule=facets.FacetRule(kind="repo"), vector=False),
            facets.FacetDef(id="b", rule=facets.FacetRule(kind="repo"), bm25=False)]
    bm, kv = facets.split_by_index({"a": "x", "b": "y"}, defs)
    assert bm == {"a": "x"} and kv == ["b=y"]


def test_query_filter_prioriza_entidades_de_partida_y_limita():
    ents = [{"_id": f"lib{i}", "type": "Library"} for i in range(50)] + [{"_id": "acme/api", "type": "Repository"}]
    defs = [facets.FacetDef(id="entity", rule=facets.FacetRule(kind="entity_ids", types=["Library", "Repository"])),
            facets.FacetDef(id="repo", rule=facets.FacetRule(kind="repo"))]
    fq = facets.query_filter(ents, ["lib7"], defs, max_values=5)
    assert fq["kv"][0] == "entity=lib7" and len(fq["kv"]) == 5                 # la de partida va primero y hay tope
    assert ("repo", ["acme/api"]) in fq["bm25"]
    assert facets.query_filter([], [], defs)["kv"] == []


def test_pipeline_lleva_el_filtro_de_facetas():
    fq = {"kv": ["entity=a", "entity=b"], "bm25": [("entity", ["A", "B"])]}
    p = vs.build_pipeline("c", "q", "ana", 4, "hybrid", "voyage-4", {"index": "i", "path": "text"}, fq)
    pipes = p[0]["$rankFusion"]["input"]["pipelines"]
    assert {"search_facets_kv": {"$in": ["entity=a", "entity=b"]}} in pipes["vector"][0]["$vectorSearch"]["filter"]["$and"]
    clause = pipes["bm25"][0]["$search"]["compound"]["filter"][-1]["compound"]
    assert clause["should"] == [{"in": {"path": "search_facets.entity", "value": ["A", "B"]}}] and clause["minimumShouldMatch"] == 1
    sin = vs.build_pipeline("c", "q", "ana", 4, "hybrid", "voyage-4", {"index": "i", "path": "text"})
    assert "search_facets_kv" not in str(sin)                                    # sin facetas, el pipeline no cambia


def test_indices_admiten_facetas_sin_nuevos_campos():
    t = setup_indexes.text_definition()
    assert t["mappings"]["fields"]["search_facets"] == {"type": "document", "dynamic": {"typeSet": "filterFields"}}
    assert [x["type"] for x in t["typeSets"][0]["types"]] == ["token", "number", "boolean", "date"]
    for d in (setup_indexes.vector_definition(), setup_indexes.auto_embed_definition("voyage-4")):
        assert {"type": "filter", "path": config.SEARCH_FACETS_KV} in d["fields"]
    # solo cambian filtros -> se puede actualizar un autoEmbed; si cambia el modelo, no
    a, b = setup_indexes.auto_embed_definition("voyage-4"), setup_indexes.auto_embed_definition("voyage-4")
    old = {"fields": [f for f in a["fields"] if f["path"] != config.SEARCH_FACETS_KV]}
    assert setup_indexes._only_filters_differ(old, b)
    assert not setup_indexes._only_filters_differ(setup_indexes.auto_embed_definition("voyage-4-lite"), b)
