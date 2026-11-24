# Lokales Deployment & Betrieb

Dieses Dokument beschreibt die Architektur des lokalen k3d-Deployments, die internen Startphasen sowie Diagnose- und Fehlerbehebungsmaßnahmen.

---

## Architektur des lokalen Deployments

Das lokale Setup basiert auf einem **k3d-Cluster** auf dem lokalen Docker-Daemon:

```mermaid
graph TD
    subgraph Host["Entwickler-Rechner (Host)"]
        Browser["Browser<br/>(localhost:8080 / api.localhost:8080 / auth.localhost:8080)"]
        Terminal["make / skaffold / kubectl"]
        Templates["templates/<br/>(Host-Verzeichnis)"]
    end

    subgraph Docker["Docker Daemon"]
        subgraph K3dCluster["k3d-Cluster (skip-local)"]
            subgraph LBNode["k3d-skip-local-serverlb"]
                Traefik["Traefik Ingress<br/>Port 8080:80, 8443:443"]
            end
            
            subgraph ServerNode["k3d Server / Agent"]
                NamespaceKRO["Namespace: kro<br/>• KRO Controller"]
                NamespaceSys["Namespace: platform-system<br/>• skip-api (platform-backend)<br/>• skip-web<br/>• capability-operator"]
                NamespaceAuth["Namespace: authentik<br/>• authentik-server / -worker<br/>• postgres, redis"]
                NamespaceUser["Namespace: team-data<br/>• App-Instanzen & PVCs"]
            end
        end
    end

    Browser --> Traefik
    Traefik --> NamespaceSys
    Traefik --> NamespaceAuth
    NamespaceSys -- "OIDC / REST-API" --> NamespaceAuth
    Terminal --> K3dCluster
    Templates -. "Mount nach /templates" .-> NamespaceSys
```

Produktive Shared Services (Authentik, MinIO, LiteLLM) betreibt das Infrastruktur-Repository. Lokal laufen Authentik (`make install-authentik`, Namespace `authentik`) und LiteLLM (`make install-litellm`, Namespace `litellm`) als Dev-Fixtures in eigenen Namespaces, sodass ein Abbruch von `skaffold dev` (`Ctrl-C`) diese nicht mit `platform-system` entfernt.

---

## Ablauf beim Starten (`make init-local`)

### Phase 1: Cluster-Erstellung (`make create-cluster`)
- Liest `deploy/local/k3d-cluster.yaml`.
- Erstellt den Cluster `skip-local` mit 1 Server und 1 Agent.
- Bindet Host-Ports an den Traefik LoadBalancer (`127.0.0.1:8080:80` und `127.0.0.1:8443:443`).
- Mountet `${PWD}/templates` als `/templates` in alle Nodes (erfordert Ausführung aus dem Repository-Root).

### Phase 2: Umgebungsdatei (`make load-env`)
- Kopiert `deploy/local/.env.example` nach `deploy/local/.env`, sofern nicht vorhanden (gitignored).
- Kustomize erzeugt daraus das Secret `platform-env` (`API_URL`, `ALLOWED_NAMESPACES`, `LITELLM_*`, `AUTHENTIK_*`, `OIDC_*`).

### Phase 3: Bootstrap (`make bootstrap`)
- Installiert KRO via Helm aus `oci://ghcr.io/kro-run/kro/kro` in den Namespace `kro`.
- Wendet `deploy/crds/application-rgd.yaml` und `deploy/crds/capabilityclaims-crd.yaml` an.
- Wartet über `kubectl wait`, bis die CRD `capabilityclaims.platform.skip.io` etabliert ist.
- Legt den lokalen Beispiel-Tenant `team-data` samt `ResourceQuota` aus `deploy/local/bootstrap/tenant-team-data.yaml` an.

### Phase 4: Authentik-Fixture (`make install-authentik`)
- Erstellt den Namespace `authentik` sowie das Secret `authentik-env` aus `deploy/local/.env`.
- Wendet `deploy/local/dependencies/authentik/` an (PostgreSQL, Redis, Server, Worker, Ingress `auth.localhost`, Blueprint-ConfigMap) und wartet auf den Rollout.
- Der Blueprint legt beim Start OIDC-Provider, Gruppen (`skip-admins`, `team-data`), Testbenutzer und den Backend-API-Token an.

### Phase 5: LiteLLM-Fixture (`make install-litellm`)
- Erstellt den Namespace `litellm` und das Secret `litellm-env` (`PROXY_MASTER_KEY`, `MISTRAL_API_KEY`).
- Installiert das Helm-Chart `oci://ghcr.io/berriai/litellm-helm` mit `deploy/local/dependencies/litellm/values.yaml` (Modelle `mistral-small`, `mistral-large`, Standalone-Postgres).
- Wird übersprungen, falls `MISTRAL_API_KEY` leer ist.

### Phase 6: Dev-Loop (`make dev`)
- Startet `skaffold dev`:
  - Baut `skip-api`, `skip-web` und `capability-operator` lokal mit Tag `:dev`.
  - Wendet das Kustomize-Overlay `deploy/local` an (Namespace `platform-system`, Deployments, RBAC, Secret `platform-env`, Ingress-Routen).
  - Streamt Pod-Logs und synchronisiert Codeänderungen live.
- CRDs und RGDs aus `deploy/crds/` sind bewusst nicht Teil von Skaffold, damit `Ctrl-C` keine laufenden Instanzen löscht. Bei Änderungen an CRDs muss `make bootstrap` erneut ausgeführt werden.

---

## Arbeitsmodi

| Modus | Befehl | Verhalten |
| :--- | :--- | :--- |
| **Erststart** | `make init-local` | Vollständiger Aufbau von Cluster, Dependencies und Dev-Loop |
| **Wiedereinstieg** | `make dev` | Startet Skaffold gegen den bestehenden Cluster |
| **Neuaufbau** | `make reset-local` (`make nuke`) | Löscht den Cluster und führt `init-local` neu aus |

### Live-Synchronisation in `make dev`
- **Python (`apps/skip-api/**/*.py`)**: File-Sync, `uvicorn` lädt mit `--reload` neu.
- **Frontend (`apps/skip-web/src/**`, `static/**`)**: File-Sync, Vite Hot Module Replacement.
- **Templates (`templates/`)**: Host-Volume-Mount, Änderungen sind sofort verfügbar.
- **Operator (`apps/capability-operator/**`)**, `Dockerfile`, `pyproject.toml`/`uv.lock`, `package.json`: Image-Rebuild und Redeploy.
- **Manifeste (`deploy/`)**: Automatisches Re-Apply durch Skaffold.

---

## Diagnose & Fehlerbehebung

### Status- und Log-Prüfung

```bash
make status
kubectl get pods -n platform-system
kubectl get pods -n authentik
curl http://api.localhost:8080/healthz

# Logs einzelner Komponenten
kubectl logs -n platform-system deploy/platform-backend -f
kubectl logs -n platform-system deploy/skip-web -f
kubectl logs -n platform-system deploy/capability-operator -f
kubectl logs -n kro deploy/kro -f
kubectl logs -n authentik deploy/authentik-server -f
kubectl logs -n authentik deploy/authentik-worker -f

# Kustomize-Overlay zur Fehlersuche rendern
make render
```

### Häufige Fehlerbilder

| Problem | Ursache | Lösung |
| :--- | :--- | :--- |
| `Port 8080 already in use` | Port 8080 oder 8443 ist auf dem Host belegt | Belegenden Prozess mit `lsof -i :8080` prüfen oder Ports in `deploy/local/k3d-cluster.yaml` anpassen |
| Template fehlt im Katalog | `template.yaml` fehlt oder ist ungültig | Katalog neu laden (`POST /api/templates/reload`); Schema mit `make test` prüfen |
| Backend findet keine Templates | Cluster wurde nicht aus dem Repository-Root erstellt | `make reset-local` aus dem Repository-Root ausführen |
| Kustomize-Fehler beim Start | `deploy/local/.env` fehlt oder Verzeichnis ist leer | `make load-env` ausführen; Ursache mit `make render` prüfen |
| `Token exchange failed` beim Login | Authentik nicht bereit oder `OIDC_*` inkonsistent zum Blueprint | `kubectl get pods -n authentik`, ggf. `make install-authentik` ausführen |
| API liefert HTTP `401` | Fehlender Bearer-Token / `X-User`-Header oder abgelaufener Token | Erneut anmelden; lokal für `curl` `-H 'X-User: dev@skip.de'` verwenden |
| `platform-backend` in `CrashLoopBackOff` | CRDs fehlen im Cluster | `make bootstrap` ausführen |
| `CapabilityClaim` bleibt `CapabilityUnavailable` | LiteLLM nicht installiert oder `MISTRAL_API_KEY` leer | `kubectl get pods -n litellm`, ggf. `make install-litellm` und `capability-operator`-Logs prüfen |
| `Phase: Failed` bei App-Deploy | KRO-Ressourcenfehler oder Image-Pull-Fehler | `kubectl describe applications.kro.run <name> -n <ns>` und `kubectl get pods -n <ns>` prüfen |
| Veraltete Container-Images | Skaffold Build-Cache | `make dev` neu starten oder `skaffold build --cache-artifacts=false` |
