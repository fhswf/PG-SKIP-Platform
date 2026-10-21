#!/usr/bin/env bash
# Legt alle Secrets an, die vor dem ersten Sync vorhanden sein muessen
# (postgres, authentik, litellm, silo, capability-operator, skip-api, skip-web).
# Aufruf aus dem Repo-Root.
export KUBECONFIG="${KUBECONFIG:-./kubeconfig}"

for ns in postgres authentik litellm silo capability-operator skip-api skip-web; do
  kubectl create namespace "$ns" --dry-run=client -o yaml | kubectl apply -f -
done

AUTHENTIK_PW="$(openssl rand -base64 36 | tr -d '/+=')"
LITELLM_PW="$(openssl rand -base64 36 | tr -d '/+=')"

# Namespace postgres
kubectl -n postgres create secret generic postgres-superuser \
  --from-literal=POSTGRES_PASSWORD="$(openssl rand -base64 36 | tr -d '/+=')"
kubectl -n postgres create secret generic postgres-app-credentials \
  --from-literal=authentik-password="$AUTHENTIK_PW" \
  --from-literal=litellm-password="$LITELLM_PW"

# Namespace authentik
# Admin-Passwort (Benutzer akadmin) per AUTHENTIK_BOOTSTRAP_PASSWORD vorgeben,
# sonst wird eines erzeugt und einmalig ausgegeben.
BOOTSTRAP_PW="${AUTHENTIK_BOOTSTRAP_PASSWORD:-}"
if [ -z "$BOOTSTRAP_PW" ]; then
  BOOTSTRAP_PW="$(openssl rand -base64 18 | tr -d '/+=')"
  BOOTSTRAP_PW_GENERATED=1
fi
if kubectl -n authentik create secret generic authentik-secret \
  --from-literal=AUTHENTIK_SECRET_KEY="$(openssl rand -base64 60 | tr -d '\n')" \
  --from-literal=AUTHENTIK_POSTGRESQL__PASSWORD="$AUTHENTIK_PW" \
  --from-literal=AUTHENTIK_BOOTSTRAP_PASSWORD="$BOOTSTRAP_PW" \
  --from-literal=AUTHENTIK_BOOTSTRAP_TOKEN="$(openssl rand -hex 32)" \
  && [ -n "${BOOTSTRAP_PW_GENERATED:-}" ]; then
  AUTHENTIK_LOGIN_HINT="Authentik-Login: akadmin / $BOOTSTRAP_PW (nur fuer den ersten Start)"
fi

# OIDC-Client und API-Token fuer die SKIP-Plattform; Authentik liest sie im
# Blueprint deploy/infrastructure/authentik/blueprint-skip.yaml, skip-web und skip-api
# bekommen unten dieselben Werte.
kubectl -n authentik create secret generic authentik-skip-oidc \
  --from-literal=SKIP_OIDC_CLIENT_ID="$(openssl rand -hex 20)" \
  --from-literal=SKIP_OIDC_CLIENT_SECRET="$(openssl rand -hex 48)" \
  --from-literal=SKIP_API_AUTHENTIK_TOKEN="$(openssl rand -hex 32)"

# Namespace litellm
kubectl -n litellm create secret generic litellm-db \
  --from-literal=username=litellm \
  --from-literal=password="$LITELLM_PW"
# Master-Key (deploy/infrastructure/litellm/values.yaml: masterkeySecretName); wird
# unten auch dem capability-operator gegeben.
kubectl -n litellm create secret generic litellm-masterkey \
  --from-literal=masterkey="sk-$(openssl rand -hex 24)"

# Namespace silo
# Ein vorhandenes Secret bleibt unangetastet: die gespeicherten Daten gehoeren
# zu den bisherigen Root-Zugangsdaten.
if kubectl -n silo get secret silo-secret >/dev/null 2>&1; then
  echo "silo-secret existiert bereits, uebersprungen"
else
  kubectl -n silo create secret generic silo-secret \
    --from-literal=MINIO_ROOT_USER=admin \
    --from-literal=MINIO_ROOT_PASSWORD="$(openssl rand -base64 36 | tr -d '/+=')"
fi

# Liest einen Schluessel aus einem vorhandenen Secret.
secret_value() {
  kubectl -n "$1" get secret "$2" -o jsonpath="{.data.$3}" | base64 -d
}

# Namespace capability-operator
kubectl -n capability-operator create secret generic capability-operator-secret \
  --from-literal=LITELLM_MASTER_KEY="$(secret_value litellm litellm-masterkey masterkey)"

# Namespace skip-api
# S3-Zugang vorerst ueber die Silo-Root-Zugangsdaten.
kubectl -n skip-api create secret generic skip-api-secret \
  --from-literal=S3_ACCESS_KEY="$(secret_value silo silo-secret MINIO_ROOT_USER)" \
  --from-literal=S3_SECRET_KEY="$(secret_value silo silo-secret MINIO_ROOT_PASSWORD)" \
  --from-literal=AUTHENTIK_API_TOKEN="$(secret_value authentik authentik-skip-oidc SKIP_API_AUTHENTIK_TOKEN)"

# Namespace skip-web
kubectl -n skip-web create secret generic skip-web-secret \
  --from-literal=OIDC_CLIENT_ID="$(secret_value authentik authentik-skip-oidc SKIP_OIDC_CLIENT_ID)" \
  --from-literal=OIDC_CLIENT_SECRET="$(secret_value authentik authentik-skip-oidc SKIP_OIDC_CLIENT_SECRET)"

# Optional: Pull-Secret fuer private GHCR-Pakete (Token mit read:packages).
if [ -n "${GHCR_TOKEN:-}" ]; then
  for ns in capability-operator skip-api skip-web; do
    kubectl -n "$ns" create secret docker-registry ghcr-pull \
      --docker-server=ghcr.io \
      --docker-username="${GHCR_USER:-token}" \
      --docker-password="$GHCR_TOKEN"
  done
fi

if [ -n "${AUTHENTIK_LOGIN_HINT:-}" ]; then
  echo ""
  echo "$AUTHENTIK_LOGIN_HINT"
fi
