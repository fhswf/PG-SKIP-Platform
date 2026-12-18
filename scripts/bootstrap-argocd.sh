#!/bin/bash
# Nur fuer die lokale Entwicklung: installiert Argo CD, das die Layer infra und
# platform aus dem Branch dev installiert (deploy/appsets/local-dev).
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

REPO=https://github.com/fhswf/PG-SKIP-Platform.git
BRANCH=dev

context="$(kubectl config current-context 2>/dev/null || true)"
if [ "$context" != k3d-skip-local ]; then
  echo "Falscher kube-context '$context', erwartet k3d-skip-local (make setup-local-dev)" >&2
  exit 1
fi
if helm status external-secrets --namespace external-secrets >/dev/null 2>&1; then
  echo "Der Cluster wurde mit make setup-local installiert. Zum Wechseln: make nuke-local-dev" >&2
  exit 1
fi
if ! git ls-remote --exit-code --heads "$REPO" "$BRANCH" >/dev/null; then
  echo "Branch $BRANCH in $REPO nicht gefunden" >&2
  exit 1
fi

# Chart-Version wie in ansible/site.yml (argocd_chart_version).
helm upgrade --install argocd argo-cd \
  --repo https://argoproj.github.io/argo-helm \
  --version 10.9.0 \
  --namespace argocd \
  --create-namespace \
  --set global.domain=argocd.localhost \
  --set 'configs.params.server\.insecure=true' \
  --set server.ingress.enabled=true \
  --set server.ingress.ingressClassName=traefik \
  --set dex.enabled=false \
  --set notifications.enabled=false \
  --wait \
  --timeout 5m

kubectl apply -f deploy/appsets/local-dev/skip-local-dev.yaml

# Erwartet eine Application je application.yaml im Arbeitsverzeichnis.
apps=()
for file in deploy/layers/{infra,platform}/*/application.yaml; do
  apps+=("application.argoproj.io/$(basename "$(dirname "$file")")")
done

echo "Warte auf die Applications aus Branch $BRANCH ..."
for attempt in $(seq 1 30); do
  kubectl --namespace argocd get "${apps[@]}" >/dev/null 2>&1 && break
  if [ "$attempt" = 30 ]; then
    echo "Argo CD hat nicht alle Applications angelegt. Ist deploy/layers in $BRANCH gepusht?" >&2
    kubectl --namespace argocd get applicationset skip-local-dev \
      -o jsonpath='{range .status.conditions[*]}{.type}: {.message}{"\n"}{end}' >&2
    exit 1
  fi
  sleep 5
done

# Der erste Start dauert, bis Operatoren, Datenbank und Images bereit sind.
kubectl --namespace argocd wait "${apps[@]}" \
  --for=jsonpath='{.status.sync.status}'=Synced --timeout=20m
kubectl --namespace argocd wait "${apps[@]}" \
  --for=jsonpath='{.status.health.status}'=Healthy --timeout=20m

./scripts/apply-authentik-blueprint.sh

cat <<'MSG'

Argo CD:  http://argocd.localhost:8080  (Benutzer admin)
  kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' | base64 -d
MSG
