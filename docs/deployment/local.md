# Lokales Deployment & Test-Workflows

In diesem Leitfaden wird detailliert beschrieben, wie das lokale Deployment der SKIP-Plattform aufgebaut ist, wie es gestartet, überwacht und bereinigt wird.

---

## 🏗️ Architektur des lokalen Deployments

Das lokale Test-Setup besteht aus einem leichtgewichtigen **k3d-Cluster**, der auf dem lokalen Docker-Daemon läuft:

```mermaid
graph TD
    subgraph Host["Entwickler-Rechner (Host)"]
        Browser["Browser<br/>(localhost:5173 / 8080)"]
        Terminal["just / skaffold / kubectl"]
    end

    subgraph Docker["Docker Daemon"]
        subgraph K3dCluster["k3d-Cluster (skip-local)"]
            subgraph LBNode["k3d-skip-local-serverlb"]
                Traefik["Traefik Ingress<br/>Port 8080:80, 8443:443"]
            end
            
            subgraph ServerNode["k3d Server / Agent"]
                NamespaceKRO["Namespace: kro<br/>• KRO Controller"]
                NamespaceSys["Namespace: platform-system<br/>• skip-api (Port 8000)<br/>• skip-web (Port 5173)<br/>• authentik (Port 9000)<br/>• minio (Port 9000/9001)<br/>• litellm (Port 4000)"]
                NamespaceUser["Namespace: team-data<br/>• Jupyter / Marimo Pods & PVCs"]
            end
        end
    end

    Browser --> Traefik
    Terminal --> K3dCluster
```

---

## 🚀 Schritt-für-Schritt Ablauf beim Starten

Wenn du `just create-local` ausführst, laufen im Hintergrund folgende Phasen ab:

### Phase 1: Cluster-Erstellung (`_create-cluster`)
- Liest [`infra/k3d/cluster.yaml`](file:///home/stefan/Schreibtisch/Git/PG-SKIP-Platform/infra/k3d/cluster.yaml).
- Erstellt einen Cluster namens `skip-local` mit 1 Server und 1 Agent.
- Bindet Host-Ports an den Traefik LoadBalancer (`127.0.0.1:8080:80` und `127.0.0.1:8443:443`).

### Phase 2: Bootstrap (`bootstrap`)
- Installiert KRO via Helm aus der offiziellen OCI-Registry (`oci://ghcr.io/kro-run/kro/kro`) in den Namespace `kro`.
- Wendet RBAC-Berechtigungen aus `infra/bootstrap/rbac/` an.
- Installiert die Plattform-Katalog-CRD `apptemplates.platform.skip.de` aus `infra/bootstrap/crds/`.
- Wartet (`kubectl wait`), bis die CRD etabliert ist.

### Phase 3: Basis-Deployment (`deploy-local`)
- Erstellt bei Bedarf `infra/deploy/overlays/local/.env` aus `.env.example`.
- Ruft `skaffold run` auf:
  - Baut die Container-Images `skip-api` und `skip-web` lokal.
  - Wendet die Kustomize-Overlays aus `infra/deploy/overlays/local` an.
  - Startet `skip-api`, `skip-web`, `authentik`, `minio`, `litellm` sowie die Ingress-Routen im Namespace `platform-system`.

### Phase 4: Template-Registrierung (`templates`)
- Wendet für jedes Template in `templates/*/` die `rgd.yaml` an.
- Wartet, bis KRO die CRD initialisiert hat.
- Wendet `catalog.yaml` an, um das Template im AppTemplate-Katalog sichtbar zu machen.

---

## 🛠️ Arbeitsmodi im Alltag

### 1. Reiner Testbetrieb (Hintergrund-Cluster)
Wenn du den Cluster einmal aufgesetzt hast und nur testen möchtest:
```bash
just create-local
```
Die Dienste laufen im Cluster. Zugriff über Ingress:
- Web: `http://localhost:8080`
- API: `http://api.localhost:8080`
- Authentik: `http://auth.localhost:8080`

### 2. Live-Entwicklung mit File-Watch & Port-Forwards
Wenn du am Code arbeitest:
```bash
just dev-local
```
Skaffold synchronisiert Änderungen, baut Images bei Bedarf inkrementell neu und stellt direkte Port-Forwards bereit:
- Web: `http://localhost:5173`
- API: `http://localhost:8000` (Swagger UI: `http://localhost:8000/docs`)
- Authentik: `http://localhost:9002` (oder via Ingress `http://auth.localhost:8080`)
- MinIO: `http://localhost:9000` (Console: `http://localhost:9001`)

---

## 🩺 Diagnose & Troubleshooting

### Cluster-Status überprüfen
```bash
just status
```

### Logs der Plattform-Komponenten anzeigen
```bash
# Logs des Backends
kubectl logs -n platform-system -l app.kubernetes.io/name=skip-api -f

# Logs des Frontends
kubectl logs -n platform-system -l app.kubernetes.io/name=skip-web -f

# Logs des KRO Controllers
kubectl logs -n kro -l app.kubernetes.io/name=kro -f
```

### Häufige Probleme und Lösungen

| Problem | Ursache | Lösung |
| :--- | :--- | :--- |
| `Port 8080 already in use` | Ein anderer lokaler Dienst belegt Port 8080 | Prüfe mit `lsof -i :8080` oder passe den Port in `infra/k3d/cluster.yaml` an |
| Template wird nicht angezeigt | `catalog.yaml` nicht angewendet | Führe `just templates` aus |
| `Phase: Failed` beim Starten eines Notebooks | KRO konnte Ressourcen nicht erzeugen oder Image nicht ziehen | Prüfe `kubectl describe jupyter <name> -n team-data` und `kubectl get pods -n team-data` |
| Vollständig blockierter Zustand | Inkonsistenter lokaler Zustand | Führe `just reset-local` (oder `just nuke`) aus |
