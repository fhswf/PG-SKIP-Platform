#!/bin/bash

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

set +a
source .env
set -a

PLATFORM_HOST=localhost

: "${AUTHENTIK_SECRET:?AUTHENTIK_SECRET fehlt}"
: "${LITELLM_MASTER_KEY:?LITELLM_MASTER_KEY fehlt}"
: "${LITELLM_SALT_KEY:?LITELLM_SALT_KEY fehlt}"
: "${LITELLM_OIDC_CLIENT_SECRET:?LITELLM_OIDC_CLIENT_SECRET fehlt}"

k3d cluster create -c "${PROJECT_ROOT}/k3d-cluster.yaml"

helm dependency build deploy/infrastructure
helm upgrade --install skip-platform deploy/infrastructure -n skip-infra --create-namespace \
  -f deploy/infrastructure/values.yaml \
  --set "authentik.server.ingress.hosts[0]=auth.${PLATFORM_HOST}" \
  --set "authentik.authentik.secret_key=${AUTHENTIK_SECRET}" \
  --set "litellm.ingress.hosts[0].host=litellm.${PLATFORM_HOST}" \
  --set "litellm.masterkey=${LITELLM_MASTER_KEY}" \
  --set "litellm.envVars.LITELLM_SALT_KEY=${LITELLM_SALT_KEY}" \
  --set "litellm.envVars.STORE_MODEL_IN_DB=${LITELLM_STORE_MODEL_IN_DB:-True}" \
  --set "litellm.envVars.PROXY_BASE_URL=http://litellm.${PLATFORM_HOST}:8080" \
  --set "platform.domain=${PLATFORM_HOST}" \
  --set "sso.litellm.clientSecret=${LITELLM_OIDC_CLIENT_SECRET}"
