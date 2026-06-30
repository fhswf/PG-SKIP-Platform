#!/usr/bin/env bash
set -euo pipefail

CLUSTER_NAME="${CLUSTER_NAME:-skip-local}"
REGISTRY_NAME="${REGISTRY_NAME:-skip-registry}"
REGISTRY_PORT="${REGISTRY_PORT:-5001}"
NAMESPACE="${NAMESPACE:-skip-local}"
INGRESS_HOST_PORT="${INGRESS_HOST_PORT:-8080}"
REGISTRY_CONFIG_FILE="${REGISTRY_CONFIG_FILE:-k3d/registries.yaml}"

KUBE_CONTEXT="k3d-${CLUSTER_NAME}"
REGISTRY_CONTAINER="k3d-${REGISTRY_NAME}"
LOCAL_REGISTRY="localhost:${REGISTRY_PORT}"
CLUSTER_REGISTRY="${REGISTRY_CONTAINER}:5000"

RUN_SKAFFOLD=false
RECREATE=false

for arg in "$@"; do
  case "$arg" in
    --dev)
      RUN_SKAFFOLD=true
      ;;
    --recreate)
      RECREATE=true
      ;;
    -h|--help)
      cat <<EOF
Usage:
  scripts/setup-local-k8s.sh [--dev] [--recreate]

Options:
  --dev        Start skaffold dev after setup
  --recreate   Delete and recreate the k3d cluster and registry

Environment variables:
  CLUSTER_NAME          default: skip-local
  REGISTRY_NAME         default: skip-registry
  REGISTRY_PORT         default: 5001
  NAMESPACE             default: skip-local
  INGRESS_HOST_PORT     default: 8080
  REGISTRY_CONFIG_FILE  default: k3d/registries.yaml

Examples:
  scripts/setup-local-k8s.sh
  scripts/setup-local-k8s.sh --recreate
  scripts/setup-local-k8s.sh --recreate --dev

After setup:
  skaffold dev --default-repo localhost:5001
EOF
      exit 0
      ;;
    *)
      echo "Unknown argument: $arg"
      exit 1
      ;;
  esac
done

require_cmd() {
  if ! command -v "$1" >/dev/null 2>&1; then
    echo "Missing required command: $1"
    echo "Please install $1 and rerun this script."
    exit 1
  fi
}

cluster_exists() {
  k3d cluster list --no-headers 2>/dev/null | awk '{print $1}' | grep -qx "${CLUSTER_NAME}"
}

registry_exists() {
  docker ps -a --format '{{.Names}}' | grep -qx "${REGISTRY_CONTAINER}"
}

echo "Checking required tools..."
require_cmd docker
require_cmd k3d
require_cmd kubectl
require_cmd skaffold

echo "Checking Docker daemon..."
docker info >/dev/null

echo "Checking repo layout..."
if [[ ! -f "pyproject.toml" ]]; then
  echo "Expected to run from repo root, but pyproject.toml was not found."
  exit 1
fi

if [[ ! -f "apps/skip-api/Dockerfile" ]]; then
  echo "Missing apps/skip-api/Dockerfile"
  exit 1
fi

if [[ ! -f "skaffold.yaml" ]]; then
  echo "Missing skaffold.yaml"
  exit 1
fi

if [[ ! -d "k8s/overlays/local" ]]; then
  echo "Missing k8s/overlays/local"
  exit 1
fi

if [[ "${RECREATE}" == "true" ]]; then
  echo "Recreating local environment..."

  if cluster_exists; then
    echo "Deleting cluster: ${CLUSTER_NAME}"
    k3d cluster delete "${CLUSTER_NAME}"
  fi

  if registry_exists; then
    echo "Deleting registry: ${REGISTRY_NAME}"
    k3d registry delete "${REGISTRY_NAME}"
  fi
fi

echo "Ensuring local registry exists: ${REGISTRY_CONTAINER} -> ${LOCAL_REGISTRY}"
if registry_exists; then
  echo "Registry already exists."
else
  k3d registry create "${REGISTRY_NAME}" --port "${REGISTRY_PORT}"
fi

echo "Writing k3d registry mirror config: ${REGISTRY_CONFIG_FILE}"
mkdir -p "$(dirname "${REGISTRY_CONFIG_FILE}")"

cat > "${REGISTRY_CONFIG_FILE}" <<EOF
mirrors:
  "${LOCAL_REGISTRY}":
    endpoint:
      - "http://${CLUSTER_REGISTRY}"
EOF

echo "Ensuring k3d cluster exists: ${CLUSTER_NAME}"
if cluster_exists; then
  echo "Cluster already exists."
  echo "Note: registry config is only applied when the cluster is created."
  echo "If image pulls fail, rerun with: scripts/setup-local-k8s.sh --recreate"
else
  k3d cluster create "${CLUSTER_NAME}" \
    --registry-use "${CLUSTER_REGISTRY}" \
    --registry-config "${REGISTRY_CONFIG_FILE}" \
    --port "${INGRESS_HOST_PORT}:80@loadbalancer"
fi

echo "Switching kubectl context to ${KUBE_CONTEXT}"
kubectl config use-context "${KUBE_CONTEXT}" >/dev/null

echo "Ensuring namespace exists: ${NAMESPACE}"
kubectl create namespace "${NAMESPACE}" \
  --dry-run=client \
  -o yaml | kubectl apply -f - >/dev/null

echo "Verifying k3d registry config inside cluster..."
if docker ps --format '{{.Names}}' | grep -qx "k3d-${CLUSTER_NAME}-server-0"; then
  docker exec "k3d-${CLUSTER_NAME}-server-0" \
    cat /etc/rancher/k3s/registries.yaml || true
else
  echo "Could not find k3d server container for verification."
fi

echo
echo "Cluster status:"
kubectl get nodes

echo
echo "Local Kubernetes environment is ready."
echo
echo "Registry:"
echo "  Host push address:       ${LOCAL_REGISTRY}"
echo "  Cluster mirror endpoint: ${CLUSTER_REGISTRY}"
echo
echo "Namespace:"
echo "  ${NAMESPACE}"
echo
echo "Run development workflow:"
echo "  skaffold dev --default-repo ${LOCAL_REGISTRY}"
echo

if [[ "${RUN_SKAFFOLD}" == "true" ]]; then
  echo "Starting Skaffold..."
  exec skaffold dev --default-repo "${LOCAL_REGISTRY}"
fi
