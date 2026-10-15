# Plattformdienste deployen

## Aufbau

| Pfad | Inhalt |
|------|--------|
| `apps/<dienst>/` | Kubernetes-Manifeste pro Dienst (kustomize), von ArgoCD synchronisiert |
| `local/<dienst>/` | Lokales Overlay (k3d) auf `apps/<dienst>`: lokale Hostnamen, kleinere Ressourcen/Volumes |
| `argocd/` | root-App und eine ArgoCD-Application pro Dienst |
| `charts/argocd/` | Helm-Chart fuer ArgoCD selbst (Bootstrap per `make argocd-bootstrap`) |

Eigene Dienste (`postgres`, `silo`) sind reine Manifeste. Upstream-Software
(`traefik`, `authentik`, `litellm`) wird per `helmCharts:` in der
`kustomization.yaml` eingebunden; die Werte stehen in `values.yaml` daneben.
ArgoCD baut die Manifeste mit `kustomize build --enable-helm` (gesetzt in
`charts/argocd/values.yaml`).

Die Plattform-Anwendungen aus `apps/` im Repo-Root (`skip-api`, `skip-web`,
`capability-operator`) liegen ebenfalls unter `deploy/apps/<name>` und ziehen
ihre Images aus `ghcr.io/fhswf/pg-skip-platform/<name>` (gebaut von
`.github/workflows/build-images.yaml`). Der Tag steht im `images:`-Block der
jeweiligen `kustomization.yaml`. Der `capability-operator` liefert die CRD
`capabilityclaims.platform.skip.io` mit aus. Die Secrets (`skip-api-secret`,
`skip-web-secret`, `capability-operator-secret`, `litellm/litellm-masterkey`)
legt `scripts/init-secrets.sh` an; der OIDC-Client fuer `skip-web` wird per
`SKIP_OIDC_CLIENT_ID`/`SKIP_OIDC_CLIENT_SECRET` uebergeben.

Manifeste lokal rendern (benoetigt `kustomize` >= v5.8 und `helm`):

```bash
kustomize build --enable-helm deploy/apps/authentik
kustomize build --enable-helm deploy/local/authentik
```

## Lokal testen (k3d)

`make local-up` legt den k3d-Cluster `skip-local` an (`local/k3d-cluster.yaml`)
und wendet die Manifeste direkt per `kubectl apply` an, ohne ArgoCD. Damit
lassen sich auch nicht gepushte Aenderungen testen. Pro Dienst wird
`local/<dienst>` verwendet, falls vorhanden, sonst `apps/<dienst>`.

- kubeconfig: `export KUBECONFIG=$(pwd)/kubeconfig-local`
- Ingress: `127.0.0.1:8080` (HTTP) und `127.0.0.1:8443` (HTTPS)
- Authentik: https://authentik.localhost:8443
- Entfernen: `make local-down`
