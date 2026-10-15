#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

CLUSTER=skip-local
APPS=(traefik postgres authentik litellm silo kro tenants capability-operator skip-api skip-web)
export KUBECONFIG="$PWD/kubeconfig-local"

fail() { echo "FEHLER: $*" >&2; exit 1; }
step() { echo ""; echo ">> $*"; }

# Wartet auf alle Deployments, StatefulSets und Jobs im Namespace. Lokal
# laeuft z.B. der postgres-provision-Job (unter ArgoCD ein PostSync-Hook)
# direkt beim apply mit.
wait_ready() {
  local ns="$1" res
  for res in $(kubectl -n "$ns" get deployment,statefulset -o name); do
    kubectl -n "$ns" rollout status "$res" --timeout=10m >/dev/null || return 1
  done
  for res in $(kubectl -n "$ns" get job -o name); do
    kubectl -n "$ns" wait --for=condition=Complete "$res" --timeout=10m >/dev/null || return 1
  done
}

step "Dependencies pruefen"
for tool in k3d kubectl kustomize helm openssl docker; do
  command -v "$tool" >/dev/null || fail "'$tool' ist nicht installiert."
done
# Erst kustomize v5.8.1 unterstuetzt Helm v4 (v5.8.0 ruft noch `helm version -c`
# auf; in kubectl ist aelteres kustomize eingebaut, daher das eigenstaendige Binary).
kustomize version | grep -qE '^v5\.(8\.([1-9]|[1-9][0-9])|9|[1-9][0-9])|^v([6-9]|[1-9][0-9])\.' \
  || fail "kustomize >= v5.8.1 benoetigt (installiert: $(kustomize version))."
echo "   ok"

step "1/3 k3d-Cluster $CLUSTER"
if k3d cluster get "$CLUSTER" >/dev/null 2>&1; then
  echo "   existiert bereits"
  k3d cluster start "$CLUSTER" >/dev/null
else
  k3d cluster create --config deploy/local/k3d-cluster.yaml
fi
k3d kubeconfig get "$CLUSTER" > "$KUBECONFIG"
kubectl wait --for=condition=Ready nodes --all --timeout=120s >/dev/null

step "2/3 Secrets anlegen (vorhandene bleiben erhalten)"
./scripts/init-secrets.sh

step "3/3 Dienste installieren"
for app in "${APPS[@]}"; do
  dir="deploy/apps/$app"
  [ -d "deploy/local/$app" ] && dir="deploy/local/$app"
  echo "   $app"
  # tenants legt nur Namespaces an (eigene Namespace-Angaben, kein Dienst-Namespace).
  ns_args=(-n "$app")
  if [ "$app" = tenants ]; then
    ns_args=()
  else
    kubectl create namespace "$app" --dry-run=client -o yaml | kubectl apply -f - >/dev/null
  fi
  manifests="$(kustomize build --enable-helm "$dir")" || fail "'$dir' laesst sich nicht bauen."
  # -n wie die Zielnamespace der ArgoCD-Application: Ressourcen ohne
  # Namespace (z.B. aus dem litellm-Chart) landen im Namespace des Dienstes.
  # Enthaelt das Manifest CRDs samt passender Ressourcen (Traefik:
  # IngressRoute), schlaegt der erste Durchlauf fuer letztere fehl; nach dem
  # Registrieren der CRDs ein zweites Mal anwenden.
  echo "$manifests" | kubectl apply "${ns_args[@]}" --server-side --force-conflicts -f - >/dev/null 2>&1 \
    || { kubectl wait --for=condition=Established crd --all --timeout=60s >/dev/null
         echo "$manifests" | kubectl apply "${ns_args[@]}" --server-side --force-conflicts -f - >/dev/null; } \
    || fail "'$app' konnte nicht angewendet werden ($dir)."
  [ "$app" = tenants ] && continue
  wait_ready "$app" || fail "'$app' ist nicht bereit geworden (kubectl -n $app get pods)."
done

echo ""
echo "=== Lokaler Cluster bereit ==="
echo "export KUBECONFIG=$KUBECONFIG"
echo "Authentik: https://authentik.localhost:8443 (selbstsigniertes Zertifikat)"
echo "SKIP:      https://skip.localhost:8443"
