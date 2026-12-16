# Container-Images bauen und bereitstellen

## Allgemeine Information

Die eigenen Dienste werden als Container-Images gebaut und in der GitHub Container Registry (GHCR) gespeichert.

## GitHub Actions

`.github/workflows/build-images.yaml` baut `skip-api`, `skip-web` und `capability-operator`. Bei Pull Requests wird nur gebaut, bei Pushes auf `main` und bei Tags `v*` auch veröffentlicht.

| Auslöser | Image-Tags |
|---|---|
| Push auf `main` | `main`, `latest`, `sha-…` |
| Git-Tag `v1.2.3` | `1.2.3`, `sha-…` |

`skip-api` enthält den Template-Katalog aus `templates/`. Eine Änderung an einem Template wirkt erst mit einem neuen Image.

## GitHub Container Registry

Die Images liegen unter `ghcr.io/fhswf/pg-skip-platform/<dienst>`.

## Konfiguration im Repository

`deploy/global/env/prod.yaml` verwendet derzeit den Tag `latest` mit `pullPolicy: Always`.

!!! note "Neues Image ausrollen"
    Ein neues `latest` ändert nichts in Git, ArgoCD rollt deshalb nichts aus. Die Pods ziehen es erst beim Neustart:

    ```bash
    kubectl -n control-plane rollout restart deployment
    ```

    Für nachvollziehbare Stände sollte ein fester Tag eingetragen werden.

## Lokale Entwicklung

`Tiltfile` und `scripts/install-local.sh` bauen die Images selbst und nutzen die Registry des k3d-Clusters.
