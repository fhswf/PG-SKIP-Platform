# Softwaretools & Toolchain

Die SKIP Plattform nutzt eine standardisierte Toolchain für Cluster-Provisionierung, GitOps-Deployment, Orchestrierung, lokale Entwicklung und Dokumentation.

---

## Tool-Übersicht

```mermaid
graph LR
    subgraph LocalDev["Entwickler-Werkzeuge"]
        Make["make<br/>(Task Runner)"]
        UV["uv<br/>(Python Package Manager)"]
        Node["Node / Vite<br/>(Frontend Tooling)"]
    end

    subgraph ContainerK8s["Cluster, GitOps & Orchestrierung"]
        Docker["Docker<br/>(Container Engine)"]
        K3d["k3d / k3s<br/>(Kubernetes Cluster)"]
        Ansible["Ansible<br/>(Server-Provisionierung)"]
        ArgoCD["ArgoCD<br/>(GitOps Controller)"]
        KRO["KRO<br/>(Resource Orchestrator)"]
        Skaffold["Skaffold<br/>(Live Dev & Deploy)"]
        Helm["Helm<br/>(Package Manager)"]
        Kustomize["Kustomize<br/>(Manifest Overlays)"]
    end

    subgraph Ecosystem["Shared Services"]
        Authentik["Authentik<br/>(Identity / OIDC)"]
        MinIO["MinIO / Silo<br/>(S3 Storage)"]
        LiteLLM["LiteLLM<br/>(LLM Gateway)"]
        Qdrant["Qdrant<br/>(Vektordatenbank)"]
    end

    Make --> K3d
    Make --> Skaffold
    Make --> UV
    Make --> Helm
    Ansible --> K3d
    Ansible --> ArgoCD
    Skaffold --> Docker
    Skaffold --> Kustomize
    Helm --> KRO
```

---

## Werkzeuge im Detail

### 1. GNU `make` – Task Runner
- **Zweck**: Zentraler Einstiegspunkt für Entwicklungs-, Test- und Deployment-Workflows über das `Makefile` im Repository-Root (`make help`).
- **Wichtigste Targets**: `make init-local`, `make dev`, `make status`, `make check`, `make reset-local`.

### 2. `k3d` & `k3s` – Kubernetes-Cluster
- **Zweck**: `k3s` dient als leichtgewichtige Kubernetes-Distribution auf Zielservern; `k3d` betreibt `k3s` lokal innerhalb von Docker-Containern (`deploy/local/k3d-cluster.yaml`).
- **Eigenschaften**: Integrierter Traefik Ingress Controller, Port-Weiterleitungen für HTTP (`8080:80`) und HTTPS (`8443:443`), Host-Mount von `templates/` nach `/templates` in allen Nodes.

### 3. Ansible – Server-Provisionierung
- **Zweck**: Automatisierte Vorbereitung von Zielservern (Systempakete, Kernel-Module, Swap-Deaktivierung), Installation von `k3s`, Helm und Grundkonfiguration für ArgoCD (`ansible/site.yml`).

### 4. ArgoCD – GitOps Continuous Delivery
- **Zweck**: Deklaratives Synchronisieren von Kubernetes-Manifesten und Helm-Charts aus Git-Repositories in produktive und Staging-Cluster.

### 5. KRO – Kube Resource Orchestrator
- **Zweck**: Deklarative Engine für Multi-Ressourcen-Graphen. Wandelt `ResourceGraphDefinition` (RGD) YAML-Dateien in Kubernetes CRDs um und verwaltet Lebenszyklus sowie Statusaggregation abgeleiteter Ressourcen (`Deployment`, `Service`, `PVC`, `Ingress`).

### 6. Skaffold – Lokaler Build- und Dev-Loop
- **Zweck**: Automatisiert Image-Builds (`skip-api`, `skip-web`, `capability-operator`) und Deployments für den lokalen Cluster (`skaffold.yaml`).
- **Verhalten bei `make dev`**: Baut Images lokal ohne Registry-Push (`push: false`, Tag `:dev`), wendet `deploy/local` via Kustomize an und synchronisiert Python- (`uvicorn --reload`) sowie Frontend-Änderungen (Vite HMR) ohne Image-Rebuild. Änderungen am `capability-operator` lösen einen Image-Rebuild aus.

### 7. Kustomize & Helm
- **Kustomize**: Komponiert umgebungsneutrale Komponenten-Manifeste unter `deploy/<komponente>/` mit dem lokalen Overlay `deploy/local` (Namespace `platform-system`, Ingress, Secret `platform-env`).
- **Helm**: Installiert Drittkomponenten wie KRO (`oci://ghcr.io/kro-run/kro/kro`) und LiteLLM (`oci://ghcr.io/berriai/litellm-helm`) sowie das Infrastruktur-Umbrella-Chart `skip-infra`.

### 8. `uv` – Python Paket- und Workspace-Manager
- **Zweck**: Verwaltet den Python-Workspace im Repository-Root (`apps/skip-api`, `apps/capability-operator`, `packages/skip-capability-sdk`, `plugins/capabilities/*`) sowie die Dependency-Gruppen `dev` (`pytest`, `ruff`, `httpx`) und `docs` (`mkdocs-material`). Einrichtung über `uv sync --all-groups`.

### 9. Shared Services
- **Authentik**: Zentraler OIDC Identity Provider und Gruppenverwaltung für SSO, App-Sharing und Teams.
- **MinIO / Silo**: S3-kompatibler Objektspeicher für Benutzer-Home-Verzeichnisse und Dateifreigaben (lokal als Dev-Fixture `pgsty/silo`).
- **LiteLLM**: OpenAI-kompatibles LLM-Gateway; der `capability-operator` provisioniert virtuelle API-Keys pro `CapabilityClaim`.
- **Qdrant**: Vektordatenbank für RAG- und Similarity-Search-Anwendungen mit Collection-basiertem JWT-RBAC.

### 10. Material for MkDocs – Dokumentation
- **Zweck**: Erzeugt die statische Dokumentationsseite inklusive Mermaid-Diagrammen und Volltextsuche (`make docs-start` unter `http://127.0.0.1:8001`).
