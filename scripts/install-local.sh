#!/bin/bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

set -a
source .env
set +a

PLATFORM_HOST=localhost
CLUSTER=skip-local
INFRA_NAMESPACE=skip-infra
APPS_NAMESPACE=skip-control-plane

# Lokale k3d-Registry (k3d-cluster.yaml); im Cluster unter derselben Adresse erreichbar.
REGISTRY=skip-registry.localhost:5001
IMAGE_TAG=dev
# Eigene Images: name|context|dockerfile
IMAGES=(
  "skip-api|.|apps/skip-api/Dockerfile"
  "skip-web|apps/skip-web|apps/skip-web/Dockerfile"
  "capability-operator|.|apps/capability-operator/Dockerfile"
)

: "${AUTHENTIK_SECRET:?AUTHENTIK_SECRET fehlt}"
: "${LITELLM_MASTER_KEY:?LITELLM_MASTER_KEY fehlt}"
: "${LITELLM_SALT_KEY:?LITELLM_SALT_KEY fehlt}"
: "${LITELLM_OIDC_CLIENT_SECRET:?LITELLM_OIDC_CLIENT_SECRET fehlt}"
: "${SKIP_OIDC_CLIENT_SECRET:?SKIP_OIDC_CLIENT_SECRET fehlt}"
: "${S3_SECRET_KEY:?S3_SECRET_KEY fehlt}"
: "${QDRANT_API_KEY:?QDRANT_API_KEY fehlt}"
S3_ACCESS_KEY="${S3_ACCESS_KEY:-admin}"

if k3d cluster get "$CLUSTER" >/dev/null 2>&1; then
  k3d cluster start "$CLUSTER"
else
  k3d cluster create -c "${PROJECT_ROOT}/k3d-cluster.yaml"
fi

# 0. KRO als eigenes Release: Helm installiert CRDs nur beim ersten install, die
#    Application-RGD im Infra-Chart braucht die RGD-CRD. 0.4.1 ist die letzte Version
#    unter ghcr.io; neuere lehnen die RGD ab (strengere CEL-Typpruefung).
helm upgrade --install kro oci://ghcr.io/kro-run/kro/kro --version 0.4.1 \
  -n kro --create-namespace --wait

# 1. Infrastruktur (postgres, silo, qdrant, authentik, litellm, Application-RGD)
helm dependency build deploy/infrastructure
helm upgrade --install skip-platform deploy/infrastructure -n "$INFRA_NAMESPACE" --create-namespace \
  -f deploy/infrastructure/values.yaml \
  --set "authentik.server.ingress.hosts[0]=auth.${PLATFORM_HOST}" \
  --set "authentik.authentik.secret_key=${AUTHENTIK_SECRET}" \
  --set "litellm.ingress.hosts[0].host=litellm.${PLATFORM_HOST}" \
  --set "litellm.masterkey=${LITELLM_MASTER_KEY}" \
  --set "litellm.envVars.LITELLM_SALT_KEY=${LITELLM_SALT_KEY}" \
  --set "litellm.envVars.STORE_MODEL_IN_DB=${LITELLM_STORE_MODEL_IN_DB:-True}" \
  --set "litellm.envVars.PROXY_BASE_URL=http://litellm.${PLATFORM_HOST}:8080" \
  --set "platform.domain=${PLATFORM_HOST}" \
  --set "sso.litellm.clientSecret=${LITELLM_OIDC_CLIENT_SECRET}" \
  --set "sso.skipPlatform.clientSecret=${SKIP_OIDC_CLIENT_SECRET}" \
  --set "sso.skipPlatform.apiToken=${AUTHENTIK_API_TOKEN:-}" \
  --set "silo.auth.rootUser=${S3_ACCESS_KEY}" \
  --set "silo.auth.rootPassword=${S3_SECRET_KEY}" \
  --set "silo.ingress.enabled=true" \
  --set "silo.ingress.host=silo.${PLATFORM_HOST}" \
  --set "qdrant.auth.apiKey=${QDRANT_API_KEY}" \
  --set "qdrant.ingress.enabled=true" \
  --set "qdrant.ingress.host=qdrant.${PLATFORM_HOST}"

# 2. Eigene Images bauen und in die lokale Registry pushen
for entry in "${IMAGES[@]}"; do
  IFS='|' read -r name context dockerfile <<<"$entry"
  docker build -t "${REGISTRY}/${name}:${IMAGE_TAG}" -f "$dockerfile" "$context"
  docker push "${REGISTRY}/${name}:${IMAGE_TAG}"
done

# 3. Anwendungen (skip-api, skip-web, capability-operator)
helm dependency build deploy/apps
helm upgrade --install skip-control-plane deploy/apps -n "$APPS_NAMESPACE" --create-namespace \
  -f deploy/apps/values.yaml \
  --set "global.platform.domain=${PLATFORM_HOST}" \
  --set "global.infraNamespace=${INFRA_NAMESPACE}" \
  --set "global.image.registry=${REGISTRY}" \
  --set "global.image.tag=${IMAGE_TAG}" \
  --set "global.image.pullPolicy=Always" \
  --set "skip-api.config.SKIP_ENV=local" \
  --set "skip-api.secret.s3AccessKey=${S3_ACCESS_KEY}" \
  --set "skip-api.secret.s3SecretKey=${S3_SECRET_KEY}" \
  --set "skip-api.secret.authentikApiToken=${AUTHENTIK_API_TOKEN:-}" \
  --set "skip-web.secret.oidcClientSecret=${SKIP_OIDC_CLIENT_SECRET}" \
  --set "capability-operator.secret.litellmMasterKey=${LITELLM_MASTER_KEY}" \
  --set "capability-operator.secret.qdrantApiKey=${QDRANT_API_KEY}"

# :dev wird bei jedem Lauf neu gebaut; bestehende Pods ziehen es erst nach einem Neustart.
kubectl -n "$APPS_NAMESPACE" rollout restart deployment
