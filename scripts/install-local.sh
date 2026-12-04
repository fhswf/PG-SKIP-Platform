#!/bin/bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

set -a
source .env
set +a

CLUSTER=skip-local
APPS_NAMESPACE=skip-control-plane

# Lokale k3d-Registry (k3d-cluster.yaml); im Cluster unter derselben Adresse erreichbar.
REGISTRY=skip-registry.localhost:5001
IMAGE_TAG=dev
# Eigene Images: name|context|dockerfile
IMAGES=(
  "skip-api|.|services/skip-api/Dockerfile"
  "skip-web|services/skip-web|services/skip-web/Dockerfile"
  "capability-operator|.|services/capability-operator/Dockerfile"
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

# Jede Komponente ist ein eigenes Helm-Release; helm-component.sh setzt die
# Werte-Kette (deploy/global, deploy/<art>/<name>, env/local.yaml) und die
# Secrets aus .env.
export DEPLOY_ENV=local APPS_NAMESPACE S3_ACCESS_KEY

# 0. KRO zuerst: die Application-RGD in platform-config braucht die KRO-CRDs.
scripts/helm-component.sh infra kro upgrade --wait

# 1. Infrastruktur (deploy/infra)
for component in postgres silo qdrant platform-config authentik litellm; do
  scripts/helm-component.sh infra "$component" upgrade
done

# 2. Eigene Images bauen und in die lokale Registry pushen
for entry in "${IMAGES[@]}"; do
  IFS='|' read -r name context dockerfile <<<"$entry"
  docker build -t "${REGISTRY}/${name}:${IMAGE_TAG}" -f "$dockerfile" "$context"
  docker push "${REGISTRY}/${name}:${IMAGE_TAG}"
done

# 3. Eigene Dienste (deploy/services), alle mit deploy/charts/skip-service
for service in skip-api skip-web capability-operator; do
  scripts/helm-component.sh services "$service" upgrade \
    --set "global.image.registry=${REGISTRY}" \
    --set "global.image.tag=${IMAGE_TAG}"
done

# :dev wird bei jedem Lauf neu gebaut; bestehende Pods ziehen es erst nach einem Neustart.
kubectl -n "$APPS_NAMESPACE" rollout restart deployment
