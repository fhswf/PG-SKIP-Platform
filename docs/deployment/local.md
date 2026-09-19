# Lokales Deployment & Test-Workflows

In diesem Leitfaden wird detailliert beschrieben, wie das lokale Deployment der SKIP-Plattform aufgebaut ist, wie es gestartet, überwacht und bereinigt wird.

---

## 🏗️ Architektur des lokalen Deployments

Das lokale Test-Setup besteht aus einem leichtgewichtigen **k3d-Cluster**, der auf dem lokalen Docker-Daemon läuft:

```mermaid
graph TD
    subgraph Host["Entwickler-Rechner (Host)"]
        Browser["Browser<br/>(localhost:8080 / api.localhost:8080)"]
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
                NamespaceUser["Namespace: team-data<br/>• App-Instanzen (Jupyter, Marimo, Open WebUI) & PVCs"]
            end
        end
    end

    Browser --> Traefik
    Traefik --> NamespaceSys
    Terminal --> K3dCluster
    Templates -. "Mount nach /templates" .-> NamespaceSys
```

Shared Services wie MinIO und LiteLLM sind **nicht** Teil des lokalen Deployments; sie werden vom Infrastruktur-Repository betrieben (siehe [Shared Services](../components/services.md)).

---

## 🚀 Schritt-für-Schritt Ablauf beim Starten

Wenn du `make init-local` ausführst, laufen im Hintergrund folgende Phasen ab:

### Phase 1: Cluster-Erstellung (`make create-cluster`)
- Liest `deploy/local/k3d-cluster.yaml`.
- Erstellt einen Cluster namens `skip-local` mit 1 Server und 1 Agent.
- Bindet Host-Ports an den Traefik LoadBalancer (`127.0.0.1:8080:80` und `127.0.0.1:8443:443`).
- Mountet `${PWD}/templates` als `/templates` in alle Nodes – deshalb muss das Kommando aus dem Repository-Root laufen.

### Phase 2: Umgebungsdatei (`make load-env`)
- Kopiert `deploy/local/.env.example` nach `deploy/local/.env`, falls die Datei noch nicht existiert (gitignored).
- Kustomize erzeugt daraus das Secret `platform-env` (`API_URL`, `ALLOWED_NAMESPACES`, `LITELLM_*`).

### Phase 3: Bootstrap (`make bootstrap`)
- Installiert KRO via Helm aus der offiziellen OCI-Registry (`oci://ghcr.io/kro-run/kro/kro`) in den Namespace `kro`.
- Wendet die CRDs/ResourceGraphDefinitionen aus `deploy/crds/` an: die generische `Application`-RGD (`application-rgd.yaml`) und die `CapabilityClaim`-CRD (`capabilityclaims-crd.yaml`).
- Wartet (`kubectl wait`), bis die CRD `capabilityclaims.platform.skip.io` etabliert ist.
- Legt den lokalen Beispiel-Tenant `team-data` samt ResourceQuota aus `deploy/local/bootstrap/tenant-team-data.yaml` an.

### Phase 4: Dev-Loop (`make dev`)
- Ruft `skaffold dev` auf:
  - Baut die Container-Images `skip-api`, `skip-web` und `capability-operator` lokal (kein Push, Tag `:dev`).
  - Wendet das Kustomize-Overlay `deploy/local` an: Namespace `platform-system`, die drei Deployments samt RBAC (`deploy/skip-api/rbac.yaml`, `deploy/capability-operator/rbac.yaml`), das Secret `platform-env` und die Ingress-Routen.
  - Bleibt im Vordergrund, streamt die Logs aller Pods und synchronisiert Codeänderungen (siehe unten).
- CRDs und RGDs aus `deploy/crds/` sind bewusst nicht Teil von Skaffold (Ctrl-C würde sie samt aller Instanzen löschen) – dafür `make bootstrap` erneut ausführen.

!!! note "Templates"
    Es gibt keine eigene Phase für Templates: Das Backend liest die `template.yaml`-Dateien direkt aus dem gemounteten Verzeichnis `/templates`. Die `rgd.yaml`-Dateien einzelner Templates werden derzeit nicht automatisch angewendet (offener Punkt), siehe [Template-System](../app-templates/index.md).

---

## 🛠️ Arbeitsmodi im Alltag

### 1. Erststart oder kompletter Neuaufbau
```bash
make init-local      # erster Start
make reset-local     # Cluster löschen und komplett neu aufsetzen (= make nuke)
```

### 2. Wiedereinstieg mit Live-Entwicklung
Wenn der Cluster bereits existiert und du am Code arbeitest:
```bash
make dev
```
Skaffold synchronisiert Änderungen und baut Images bei Bedarf inkrementell neu:
- **Python** (`apps/skip-api/**/*.py`): File-Sync, uvicorn lädt per `--reload` neu.
- **Frontend** (`apps/skip-web/src/**`, `static/**`): File-Sync, Vite Hot Module Replacement.
- **Templates** (`templates/`): Host-Mount, Änderungen sind sofort sichtbar.
- **Operator** (`apps/capability-operator/**`): Image-Rebuild und Redeploy.
- `Dockerfile`, `pyproject.toml`/`uv.lock`, `package.json`: Image-Rebuild und Redeploy.
- Manifeste unter `deploy/`: werden neu applied.

**Ctrl-C** beendet Skaffold und räumt die Deployments aus dem Cluster; der Cluster selbst bleibt bestehen.

### Zugriff
Es gibt keine Port-Forwards; alles läuft über den Traefik-Ingress (`deploy/local/ingress.yaml`):
- Web: `http://localhost:8080`
- API: `http://api.localhost:8080` (Swagger UI: `http://api.localhost:8080/docs`)

Für CLI-Tools, die `*.localhost` nicht auflösen: `127.0.0.1 api.localhost` in `/etc/hosts` eintragen oder `curl -H 'Host: api.localhost' http://localhost:8080/healthz`.

---

## 🩺 Diagnose & Troubleshooting

### Cluster-Status überprüfen
```bash
make status                        # KRO-Pods, RGDs, CapabilityClaims
kubectl get pods -n platform-system
curl http://api.localhost:8080/healthz
```

### Logs der Plattform-Komponenten anzeigen
```bash
# Logs des Backends
kubectl logs -n platform-system deploy/platform-backend -f

# Logs des Frontends
kubectl logs -n platform-system deploy/skip-web -f

# Logs des Capability-Operators
kubectl logs -n platform-system deploy/capability-operator -f

# Logs des KRO Controllers
kubectl logs -n kro deploy/kro -f
```

### Kustomize-Overlay rendern
```bash
make render    # = kubectl kustomize deploy/local, zeigt die genaue Ursache bei Skaffold-Fehlern
```

### Häufige Probleme und Lösungen

| Problem | Ursache | Lösung |
| :--- | :--- | :--- |
| `Port 8080 already in use` | Ein anderer lokaler Dienst belegt Port 8080 (oder 8443) | Prüfe mit `lsof -i :8080` oder passe die Ports in `deploy/local/k3d-cluster.yaml` an (dann auch `API_URL` in `apps/skip-web/.env`) |
| Template wird nicht angezeigt | `template.yaml` fehlt oder ungültig | Katalog neu einlesen: `curl -X POST -H 'X-User: dev@skip.de' http://api.localhost:8080/api/templates/reload`; Parsing prüfen mit `make test` |
| Backend findet keine Templates | Cluster wurde nicht aus dem Repository-Root erstellt, der Mount zeigt ins Leere | `make reset-local` aus dem Repository-Root |
| Skaffold bricht mit Kustomize-Fehler ab | `deploy/local/.env` fehlt oder ein referenziertes Verzeichnis ist leer | `make load-env`, Ursache mit `make render` anzeigen |
| Backend-Pod `CrashLoopBackOff` | Bootstrap nicht ausgeführt (CRDs fehlen) | `kubectl logs -n platform-system deploy/platform-backend`, dann `make bootstrap` |
| CapabilityClaim bleibt `ProvisioningFailed` | Kein erreichbares LiteLLM (lokal erwartet, `.env` enthält Dummy-Werte) | `kubectl logs -n platform-system deploy/capability-operator`; `forbidden` deutet auf fehlende RBAC in `deploy/capability-operator/rbac.yaml` |
| `Phase: Failed` beim Starten einer App | KRO konnte Ressourcen nicht erzeugen oder Image nicht ziehen | Prüfe `kubectl describe applications.kro.run <name> -n team-data` und `kubectl get pods -n team-data` |
| Images werden nicht aktualisiert | Skaffold-Cache | `make dev` neu starten oder `skaffold build --cache-artifacts=false` |
| Vollständig blockierter Zustand | Inkonsistenter lokaler Zustand | Führe `make reset-local` (oder `make nuke`) aus |
