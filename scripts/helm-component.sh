#!/usr/bin/env bash
# Rendert oder installiert EINE Komponente aus deploy/infra oder deploy/services
# mit Helm – mit derselben Werte-Kette, die Argo CD benutzt
# (deploy/appsets/*.yaml):
#
#   deploy/global/values.yaml            (nur eigene Charts)
#   deploy/global/env/<env>.yaml         (nur eigene Charts)
#   deploy/<kind>/<name>/values.yaml
#   deploy/<kind>/<name>/env/<env>.yaml  (optional)
#
# Aufruf: helm-component.sh <infra|services> <name> <template|upgrade> [helm-Argumente...]
#
#   DEPLOY_ENV      Umgebung, Standard: local
#   APPS_NAMESPACE  Namespace der eigenen Dienste, Standard: skip-control-plane
#
# Fuer DEPLOY_ENV=local kommen die Secrets aus der Umgebung (Variablen aus .env,
# siehe example.env); in den anderen Umgebungen stehen sie in env/<env>.yaml.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

kind="${1:?infra|services}"
name="${2:?Name der Komponente}"
action="${3:?template|upgrade}"
shift 3

env_name="${DEPLOY_ENV:-local}"
dir="deploy/${kind}/${name}"
[ -d "$dir" ] || { echo "Unbekannte Komponente: $dir" >&2; exit 1; }

# Liest einen Schluessel aus app.yaml (flache key: value-Zeilen).
field() {
  sed -n "s/^$1:[[:space:]]*//p" "$dir/app.yaml" \
    | sed -e 's/[[:space:]]*#.*$//' -e 's/^"//' -e 's/"$//' | head -n 1
}

case "$kind" in
  services)
    namespace="${APPS_NAMESPACE:-skip-control-plane}"
    chart=(deploy/charts/skip-service)
    global_values=true
    ;;
  infra)
    namespace="$(field namespace)"
    global_values="$(field globalValues)"
    chart_path="$(field chartPath)"
    if [ -n "$chart_path" ]; then
      chart=("$chart_path")
    else
      repo="$(field chartRepo)"
      case "$repo" in
        http://*|https://*) chart=("$(field chartName)" --repo "$repo") ;;
        *)                  chart=("oci://${repo}/$(field chartName)") ;;
      esac
      chart+=(--version "$(field chartVersion)")
    fi
    ;;
  *) echo "Unbekannte Art: $kind (infra|services)" >&2; exit 1 ;;
esac

values=()
if [ "$global_values" = "true" ]; then
  values+=(-f deploy/global/values.yaml)
  [ -f "deploy/global/env/${env_name}.yaml" ] && values+=(-f "deploy/global/env/${env_name}.yaml")
fi
values+=(-f "$dir/values.yaml")
[ -f "$dir/env/${env_name}.yaml" ] && values+=(-f "$dir/env/${env_name}.yaml")

# Secrets aus .env (nur lokal).
secrets=()
if [ "$env_name" = "local" ]; then
  case "$kind/$name" in
    infra/authentik)
      secrets+=(--set-string "authentik.secret_key=${AUTHENTIK_SECRET:?AUTHENTIK_SECRET fehlt}") ;;
    infra/litellm)
      secrets+=(--set-string "masterkey=${LITELLM_MASTER_KEY:?LITELLM_MASTER_KEY fehlt}"
                --set-string "envVars.LITELLM_SALT_KEY=${LITELLM_SALT_KEY:?LITELLM_SALT_KEY fehlt}"
                --set-string "envVars.STORE_MODEL_IN_DB=${LITELLM_STORE_MODEL_IN_DB:-True}") ;;
    infra/platform-config)
      secrets+=(--set-string "sso.litellm.clientSecret=${LITELLM_OIDC_CLIENT_SECRET:?LITELLM_OIDC_CLIENT_SECRET fehlt}"
                --set-string "sso.skipPlatform.clientSecret=${SKIP_OIDC_CLIENT_SECRET:?SKIP_OIDC_CLIENT_SECRET fehlt}"
                --set-string "sso.skipPlatform.apiToken=${AUTHENTIK_API_TOKEN:-}") ;;
    infra/silo)
      secrets+=(--set-string "auth.rootUser=${S3_ACCESS_KEY:-admin}"
                --set-string "auth.rootPassword=${S3_SECRET_KEY:?S3_SECRET_KEY fehlt}") ;;
    infra/qdrant)
      secrets+=(--set-string "auth.apiKey=${QDRANT_API_KEY:?QDRANT_API_KEY fehlt}") ;;
    services/skip-api)
      secrets+=(--set-string "secret.data.S3_ACCESS_KEY=${S3_ACCESS_KEY:-admin}"
                --set-string "secret.data.S3_SECRET_KEY=${S3_SECRET_KEY:?S3_SECRET_KEY fehlt}"
                --set-string "secret.data.AUTHENTIK_API_TOKEN=${AUTHENTIK_API_TOKEN:-}") ;;
    services/skip-web)
      secrets+=(--set-string "secret.data.OIDC_CLIENT_SECRET=${SKIP_OIDC_CLIENT_SECRET:?SKIP_OIDC_CLIENT_SECRET fehlt}") ;;
    services/capability-operator)
      secrets+=(--set-string "secret.data.LITELLM_MASTER_KEY=${LITELLM_MASTER_KEY:?LITELLM_MASTER_KEY fehlt}"
                --set-string "secret.data.QDRANT_API_KEY=${QDRANT_API_KEY:?QDRANT_API_KEY fehlt}") ;;
  esac
fi

case "$action" in
  template)
    exec helm template "$name" "${chart[@]}" -n "$namespace" --include-crds \
      "${values[@]}" ${secrets[@]+"${secrets[@]}"} "$@" ;;
  upgrade)
    exec helm upgrade --install "$name" "${chart[@]}" -n "$namespace" --create-namespace \
      "${values[@]}" ${secrets[@]+"${secrets[@]}"} "$@" ;;
  *) echo "Unbekannte Aktion: $action (template|upgrade)" >&2; exit 1 ;;
esac
