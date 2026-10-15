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
`capability-operator`) liegen ebenfalls unter `deploy/apps/<name>`:

- Images: `ghcr.io/fhswf/pg-skip-platform/<name>`, gebaut von
  `.github/workflows/build-images.yaml`. Der Tag ist im `images:`-Block der
  jeweiligen `kustomization.yaml` auf eine Version gepinnt und in
  `versions.yml` dokumentiert.
- Private Pakete: `GHCR_TOKEN` (PAT mit `read:packages`, optional
  `GHCR_USER`) vor `scripts/init-secrets.sh` setzen; das Skript legt dann das
  Pull-Secret `ghcr-pull` an, das die Deployments referenzieren.
- `capability-operator` liefert die CRD `capabilityclaims.platform.skip.io`
  mit aus.
- `kro` installiert KRO und die Application-RGD, ueber die `skip-api`
  Anwendungen anlegt. KRO ist auf 0.4.1 gepinnt, neuere Versionen lehnen die
  RGD ab.
- `tenants` legt die Gruppen-Namespaces (z. B. `team-data`) samt Quota an.
- Login: Authentik legt per Blueprint (`apps/authentik/blueprint-skip.yaml`)
  den OIDC-Client `skip-platform` und den API-Token fuer `skip-api` an. Die
  Werte erzeugt `scripts/init-secrets.sh` im Secret
  `authentik/authentik-skip-oidc` und uebernimmt sie in `skip-web-secret` und
  `skip-api-secret`. Plattform-Admins werden in Authentik der Gruppe
  `skip-admins` zugeordnet.

Manifeste lokal rendern (benoetigt `kustomize` >= v5.8.1 und `helm`):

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
- SKIP: https://skip.localhost:8443
- Entfernen: `make local-down`
