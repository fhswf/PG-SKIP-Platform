#!/bin/bash
set -euo pipefail

# Relative manifest paths also work when invoked outside the repository root.
cd "$(dirname "${BASH_SOURCE[0]}")/.."

# Nur fuer die lokale Entwicklung. In Produktion installiert Argo CD die Layer
# (deploy/appsets).
context="$(kubectl config current-context 2>/dev/null || true)"
if [ "$context" != k3d-skip-local ]; then
  echo "Falscher kube-context '$context', erwartet k3d-skip-local (make setup-local)" >&2
  exit 1
fi
if kubectl get namespace argocd >/dev/null 2>&1; then
  echo "Argo CD verwaltet diesen Cluster (make setup-local-dev). Zum Wechseln: make nuke-local" >&2
  exit 1
fi
environment_values=deploy/environments/local.yaml

# Validate the domain and ingress configuration before changing the cluster.
helm template authentik-ingress deploy/charts/ingress \
  --namespace authentik \
  --values deploy/layers/platform/authentik/values.yaml \
  --values "$environment_values" >/dev/null

helm template litellm-ingress deploy/charts/ingress \
  --namespace litellm \
  --values deploy/layers/platform/litellm/ingress.yaml \
  --values "$environment_values" >/dev/null

# External-Secrets installieren
helm repo add external-secrets https://charts.external-secrets.io
helm repo update external-secrets

helm upgrade --install external-secrets external-secrets/external-secrets \
  --version 2.15.0 \
  --namespace external-secrets \
  --create-namespace \
  --values deploy/layers/infra/external-secrets/values.yaml \
  --wait

# KRO und die Application-RGD, aus der skip-api Anwendungen deployt.
helm upgrade --install kro oci://ghcr.io/kro-run/kro/kro \
  --version 0.4.1 \
  --namespace kro \
  --create-namespace \
  --values deploy/layers/infra/kro/values.yaml \
  --wait \
  --timeout 5m

kubectl wait --for=condition=Established \
  crd/resourcegraphdefinitions.kro.run \
  --timeout=120s

kubectl apply -f deploy/layers/infra/kro/manifests/

kubectl wait --for=jsonpath='{.status.state}'=Active \
  resourcegraphdefinition.kro.run/application \
  --timeout=120s

# Silo installieren
kubectl create namespace silo --dry-run=client -o yaml |
  kubectl apply -f -

kubectl apply -f deploy/layers/platform/silo/manifests/

kubectl wait --namespace silo \
  --for=condition=Ready \
  externalsecret/silo-credentials \
  --timeout=120s

helm upgrade --install silo oci://ghcr.io/pgsty/charts/silo \
  --version 7.3.5 \
  --namespace silo \
  --create-namespace \
  --values deploy/layers/platform/silo/values.yaml \
  --wait \
  --timeout 5m

# CloudNativePG installieren, bevor Cluster-Ressourcen angelegt werden.
helm repo add cnpg https://cloudnative-pg.github.io/charts
helm repo update cnpg

helm upgrade --install cnpg cnpg/cloudnative-pg \
  --version 0.30.0 \
  --namespace cnpg-system \
  --create-namespace \
  --values deploy/layers/infra/cloudnative-pg/values.yaml \
  --wait \
  --timeout 5m

kubectl wait --for=condition=Established \
  crd/clusters.postgresql.cnpg.io \
  crd/databases.postgresql.cnpg.io \
  crd/databaseroles.postgresql.cnpg.io \
  --timeout=120s

# Gemeinsamer PostgreSQL-Cluster mit eigenen Datenbanken und Rollen je App.
kubectl create namespace db --dry-run=client -o yaml |
  kubectl apply -f -

kubectl apply -f deploy/layers/infra/db/manifests/cluster.yaml

kubectl wait --namespace db \
  --for=condition=Ready \
  cluster.postgresql.cnpg.io/platform-postgres \
  --timeout=10m

kubectl apply -f deploy/layers/infra/db/manifests/

kubectl wait --namespace db \
  --for=condition=Ready \
  externalsecret/database-ca \
  --timeout=120s

for app in authentik litellm; do
  kubectl wait --namespace db \
    --for=jsonpath='{.status.applied}'=true \
    "databaserole.postgresql.cnpg.io/$app" \
    --timeout=5m
  kubectl wait --namespace db \
    --for=jsonpath='{.status.applied}'=true \
    "database.postgresql.cnpg.io/$app" \
    --timeout=5m
done

# Authentik: Signaturschluessel und synchronisierte DB-Zugangsdaten bereitstellen.
kubectl create namespace authentik --dry-run=client -o yaml |
  kubectl apply -f -

kubectl apply -f deploy/layers/platform/authentik/manifests/

kubectl wait --namespace authentik \
  --for=condition=Ready \
  externalsecret/authentik-credentials \
  externalsecret/authentik-database \
  --timeout=120s

# OIDC-Client, API-Token und Blueprint fuer skip-web und skip-api.
kubectl apply -f deploy/layers/platform/authentik/local/manifests/

kubectl wait --namespace authentik \
  --for=condition=Ready \
  externalsecret/skip-platform-oidc \
  externalsecret/authentik-local-admin \
  --timeout=120s

helm repo add authentik https://charts.goauthentik.io
helm repo update authentik

helm upgrade --install authentik authentik/authentik \
  --version 2026.8.4 \
  --namespace authentik \
  --create-namespace \
  --values deploy/layers/platform/authentik/values.yaml \
  --values deploy/layers/platform/authentik/local/values.yaml \
  --wait \
  --timeout 10m

./scripts/apply-authentik-blueprint.sh

helm upgrade --install authentik-ingress deploy/charts/ingress \
  --namespace authentik \
  --values deploy/layers/platform/authentik/values.yaml \
  --values "$environment_values" \
  --wait \
  --timeout 2m

# LiteLLM: stabile Schluessel und DB-Zugangsdaten vor dem Migrations-Hook.
kubectl create namespace litellm --dry-run=client -o yaml |
  kubectl apply -f -

kubectl apply -f deploy/layers/platform/litellm/manifests/

kubectl wait --namespace litellm \
  --for=condition=Ready \
  externalsecret/litellm-credentials \
  externalsecret/litellm-database \
  --timeout=120s

helm upgrade --install litellm oci://ghcr.io/berriai/litellm/chart/litellm \
  --version 1.114.0 \
  --namespace litellm \
  --create-namespace \
  --values deploy/layers/platform/litellm/values.yaml \
  --wait \
  --wait-for-jobs \
  --timeout 15m

helm upgrade --install litellm-ingress deploy/charts/ingress \
  --namespace litellm \
  --values deploy/layers/platform/litellm/ingress.yaml \
  --values "$environment_values" \
  --wait \
  --timeout 2m
