# Tools & Toolchain

Die SKIP-Plattform setzt auf eine moderne, standardisierte und erprobte Toolchain für Entwicklung, Containerisierung, Orchestrierung und Dokumentation.

---

## 🛠️ Tool-Übersicht

```mermaid
graph LR
    subgraph LocalDev["Entwickler-Werkzeuge"]
        Just["just<br/>(Task Runner)"]
        UV["uv<br/>(Python Package Manager)"]
        Node["Node / Vite<br/>(Frontend Tooling)"]
    end

    subgraph ContainerK8s["Cluster & Orchestrierung"]
        Docker["Docker<br/>(Container Engine)"]
        K3d["k3d / k3s<br/>(Lokaler Cluster)"]
        KRO["KRO<br/>(Resource Orchestrator)"]
        Skaffold["Skaffold<br/>(Live Dev & Deploy)"]
        Helm["Helm<br/>(Package Manager)"]
        Kustomize["Kustomize<br/>(Manifest Overlays)"]
    end

    subgraph Ecosystem["Plattform-Services"]
        MinIO["MinIO<br/>(S3 Storage)"]
        LiteLLM["LiteLLM<br/>(LLM Gateway)"]
    end

    Just --> K3d
    Just --> Skaffold
    Just --> UV
    Skaffold --> Docker
    Skaffold --> Kustomize
```

---

## 🔍 Die Tools im Detail

### 1. [`just`](https://github.com/casey/just) – Command & Task Runner
- **Zweck**: Zentraler Einstiegspunkt für alle Entwicklungs-, Test- und Deployment-Workflows.
- **Warum `just`?**: Viel lesbarer und mächtiger als klassisches `make`, unterstützt Umgebungsvariablen, Shell-Optionen und direkte Parameterübergabe.
- **Wichtigste Tasks**: `just create-local`, `just dev-local`, `just reset-local`, `just status`, `just templates`.

### 2. [`k3d`](https://k3d.io/) & [`k3s`](https://k3s.io/) – Lokaler Kubernetes-Cluster
- **Zweck**: Startet vollständige Kubernetes-Cluster (K3s) innerhalb von Docker-Containern.
- **Konfiguration**: [`infra/k3d/cluster.yaml`](file:///home/stefan/Schreibtisch/Git/PG-SKIP-Platform/infra/k3d/cluster.yaml).
- **Vorteile**:
  - Extrem ressourcensparend und schnell startend (< 15 Sekunden).
  - Integrierter Traefik Ingress Controller.
  - Vorkonfigurierte Port-Weiterleitungen für HTTP (`8080:80`) und HTTPS (`8443:443`).

### 3. [`kro`](https://kro.run/) – Kube Resource Orchestrator
- **Zweck**: Deklarative Engine zur Definition von Multi-Ressourcen-Graphen.
- **Funktionsweise**: Wandelt `ResourceGraphDefinition` (RGD) YAML-Dateien in echte Kubernetes Custom Resource Definitions (CRDs) um und verwaltet deren Lebenszyklus und Statusaggregation.

### 4. [`skaffold`](https://skaffold.dev/) – Continuous Development & Deployment
- **Zweck**: Automatisiert den Build-, Push- und Deployment-Zyklus für Kubernetes-Apps.
- **Konfiguration**: [`skaffold.yaml`](file:///home/stefan/Schreibtisch/Git/PG-SKIP-Platform/skaffold.yaml).
- **Features in SKIP**:
  - Lokale Container-Builds ohne Push (`push: false`) direkt in den k3d-Container-Daemon.
  - Automatisches Port-Forwarding von `skip-api` (Port 8000), `skip-web` (Port 5173) und `minio` (Port 9000/9001).
  - Datei-Beobachtung (File Watching) mit Live-Reload bei Codeänderungen (`just dev-local`).

### 5. [`kustomize`](https://kustomize.io/) & [`helm`](https://helm.sh/)
- **Kustomize**: Strukturiert Kubernetes-Manifeste in `base` und `overlays/local` bzw. `overlays/prod` ohne Templatesprache.
- **Helm**: Wird im Bootstrap-Schritt verwendet, um KRO direkt aus der OCI-Registry (`oci://ghcr.io/kro-run/kro/kro`) zu installieren.

### 6. [`uv`](https://github.com/astral-sh/uv) – Python Paket- und Workspace-Manager
- **Zweck**: Extrem schneller Python-Paketmanager (in Rust geschrieben).
- **Einsatz**: Verwaltet das Root-Workspace, die Abhängigkeiten von `skip-api` und das `mkdocs`-Dokumentations-Setup.

### 7. SvelteKit & Tailwind CSS – Frontend-Tooling
- **SvelteKit 2 / Svelte 5**: Modernes, reaktives Web-Framework mit nativer TypeScript-Unterstützung.
- **Tailwind CSS v4**: Utility-First CSS-Framework für modernes, ansprechendes UI-Design.
- **Bits UI & shadcn-svelte**: Zugängliche, ungestylte bzw. vorformatierte UI-Primitives.

### 8. MinIO & LiteLLM – Integrierte Services
- **MinIO**: S3-kompatibler Objektspeicher.
- **LiteLLM**: OpenAI-kompatibles LLM-Gateway zur KI-Modell-Anbindung.

### 9. Material for MkDocs – Dokumentation
- **Zweck**: Generierung dieser statischen Dokumentationsseite mit Suchfunktion, Dark-Mode und Mermaid-Diagrammen.
- **Befehl**: `just docs-start`

---

👉 **Weiterführend**: Ein kompaktes Cheatsheet mit den wichtigsten Befehlen für den Entwicklungsalltag findest du im **[Entwickler-Befehle Guide](commands-guide.md)**.
