#!/bin/bash
# Richtet OIDC-Client, Gruppen und API-Token im lokalen Authentik ein.
set -euo pipefail

# Authentik wendet Blueprints sonst erst verzoegert an; beim ersten Start
# fehlen kurz noch akadmin, Flows oder das Signaturzertifikat.
echo "Wende Authentik-Blueprint skip-platform an ..."
for attempt in $(seq 1 30); do
  if output="$(kubectl --namespace authentik exec deploy/authentik-worker -- \
    ak apply_blueprint mounted/cm-authentik-blueprint-skip-platform/skip-platform.yaml 2>&1)"; then
    break
  fi
  if [ "$attempt" = 30 ]; then
    echo "$output" >&2
    echo "Authentik-Blueprint konnte nicht angewendet werden" >&2
    exit 1
  fi
  sleep 10
done
