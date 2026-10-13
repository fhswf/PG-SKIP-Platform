# Authentik

Identity Provider (SSO/OIDC) fuer die SKIP-Dienste. Chart `authentik`
(`https://charts.goauthentik.io`), eigene PostgreSQL (`postgres.yaml`,
StatefulSet, 5Gi `local-path`). Erreichbar unter
`https://authentik.172-17-204-135.sslip.io:30443` (nur EduVPN).

## Secrets (vor dem ersten Sync anlegen)

Die Secrets sind nicht Teil der Manifeste. Ohne sie bleiben Pods im Zustand
`CreateContainerConfigError`. Entweder manuell oder als SealedSecret
(siehe README Phase 11) committen - nie im Klartext.

```bash
export KUBECONFIG=./kubeconfig
kubectl create namespace authentik --dry-run=client -o yaml | kubectl apply -f -

PGPW="$(openssl rand -base64 36 | tr -d '/+=')"

kubectl -n authentik create secret generic authentik-postgres-secret \
  --from-literal=POSTGRES_PASSWORD="$PGPW"

kubectl -n authentik create secret generic authentik-secret \
  --from-literal=AUTHENTIK_SECRET_KEY="$(openssl rand -base64 60 | tr -d '\n')" \
  --from-literal=AUTHENTIK_POSTGRESQL__PASSWORD="$PGPW" \
  --from-literal=AUTHENTIK_BOOTSTRAP_PASSWORD='<admin-passwort>' \
  --from-literal=AUTHENTIK_BOOTSTRAP_TOKEN="$(openssl rand -hex 32)"
```

`AUTHENTIK_SECRET_KEY` nach der Inbetriebnahme **nie mehr aendern** und
sichern. Das Bootstrap-Passwort gilt nur fuer den ersten Start (Benutzer
`akadmin`).

## Pruefen

```bash
kubectl -n authentik get pods
```

Erstes Login: `https://authentik.172-17-204-135.sslip.io:30443/if/flow/initial-setup/`
bzw. mit `akadmin` und dem Bootstrap-Passwort.

## Anbindung der Dienste (Folgeschritte)

Pro Dienst in Authentik einen OAuth2/OIDC-Provider + Application anlegen,
dann: ArgoCD (`oidc.config` in `apps/core/argocd/configmap.yaml`), Harbor
(OIDC-Auth), spaeter LiteLLM/Open WebUI. Issuer-URL und Zertifikat muessen
fuer die Clients erreichbar/vertraut sein. Aktuell liefert Traefik sein
selbstsigniertes Default-Zertifikat; dem vertrauen die Clients nicht. Ein
Zertifikat der FH-PKI oder einer eigenen CA laesst sich als Secret in
Traefik einbinden (`TLSStore`/`tls.secretName`), cert-manager ist dafuer
nicht noetig.
