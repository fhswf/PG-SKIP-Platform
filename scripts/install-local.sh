#!/bin/bash
# Lokaler k3d-Cluster mit Infrastruktur- und Plattform-Layer. Die eigenen
# Dienste (skip-api, skip-web, capability-operator) startet danach `tilt up`.
#
#   install-local.sh           Layer aus dem Arbeitsverzeichnis, per Helm
#   install-local.sh argocd    Layer aus dem Branch dev, per Argo CD
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

case "${1:-}" in
  "") bootstrap=./scripts/bootstrap.sh ;;
  argocd) bootstrap=./scripts/bootstrap-argocd.sh ;;
  *) echo "Aufruf: install-local.sh [argocd]" >&2; exit 1 ;;
esac

CLUSTER=skip-local

if k3d cluster get "$CLUSTER" >/dev/null 2>&1; then
  k3d cluster start "$CLUSTER"
else
  k3d cluster create -c k3d-cluster.yaml
fi

# Das Bootstrap-Skript arbeitet im aktuellen kube-context: nie einen anderen Cluster treffen.
if [ "$(kubectl config current-context 2>/dev/null)" != "k3d-${CLUSTER}" ]; then
  kubectl config use-context "k3d-${CLUSTER}"
fi

"$bootstrap"

cat <<'MSG'

Fertig. Eigene Dienste mit Hot-Reload starten:  tilt up
  skip-web:   http://skip.localhost:8080
  Authentik:  http://auth.localhost:8080  (Benutzer akadmin)
Beim ersten Start erzeugtes akadmin-Passwort:
  kubectl -n authentik get secret authentik-local-admin -o jsonpath='{.data.password}' | base64 -d
MSG
