#!/usr/bin/env bash
# ============================================================
#  scripts/sync_secrets.sh
#  Sube los secrets del PROYECTO de Agent Engine de la rama (context = AGENTENGINE_CONTEXT).
#  Los valores salen del .env de la rama, que hereda los de main:
#    LLM_API_KEY      <- MEMORY_LLM_API_KEY   (clave del LLM de la memoria)
#    MONGODB_URI      <- MONGODB_URI
#    VOYAGE_API_KEY   <- VOYAGE_API_KEY
#    MONGODB_DATABASE <- MEMORY_MONGODB_DATABASE  (unico valor propio de la rama: <rama>_memory)
#  Uso:   ./scripts/sync_secrets.sh             (sube los secrets)
#         DRY_RUN=1 ./scripts/sync_secrets.sh   (solo muestra lo que haria; no sube nada)
#  Requisito: el proyecto de la rama existe y tu usuario es PROJECT_OWNER.
#  Los valores nunca se imprimen: van por stdin, no por argumentos.
# ============================================================
set -euo pipefail
cd "$(dirname "$0")/.."

[ -f .env ] || { echo "Falta .env en $(pwd)"; exit 1; }
set -a; source .env; set +a
command -v agentengine >/dev/null || { echo "Instala la CLI 'agentengine' primero."; exit 1; }

CTX="${AGENTENGINE_CONTEXT:-}"
[ -n "$CTX" ] || { echo "Falta AGENTENGINE_CONTEXT en .env (lo fija branch_env.py)."; exit 1; }
for v in MONGODB_URI VOYAGE_API_KEY MEMORY_LLM_API_KEY MEMORY_MONGODB_DATABASE; do
  [ -n "${!v:-}" ] || { echo "Falta $v en .env"; exit 1; }
done

put() {  # put <nombre-secret> <valor>
  echo "+ agentengine secret set $1 --project-scope --context $CTX   (valor oculto)"
  [ -n "${DRY_RUN:-}" ] && return 0
  printf %s "$2" | agentengine secret set "$1" --stdin --project-scope --context "$CTX" \
    || { echo "ERROR subiendo $1 (¿sesion caducada? agentengine auth login · ¿eres PROJECT_OWNER?)"; exit 1; }
}

echo "== Secrets del proyecto de Agent Engine '$CTX' (BBDD de memoria: $MEMORY_MONGODB_DATABASE)"
put MONGODB_URI "$MONGODB_URI"
put VOYAGE_API_KEY "$VOYAGE_API_KEY"
put LLM_API_KEY "$MEMORY_LLM_API_KEY"
put MONGODB_DATABASE "$MEMORY_MONGODB_DATABASE"
echo "Hecho. Comprueba en la consola de Agent Engine (Secrets) que aparecen los 4."
