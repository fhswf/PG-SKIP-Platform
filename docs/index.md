# SKIP Plattform Dokumentation

Willkommen zur offiziellen Dokumentation der **SKIP Plattform** der FH Südwestfalen.

SKIP ist eine moderne, cloud-native Plattform zur deklarativen Bereitstellung, Verwaltung und Nutzung von Anwendungs-Templates (wie Jupyter Notebooks, Marimo Notebooks, APIs und Datenanalyse-Workspaces) auf Kubernetes.

---

## 🎯 Was ist die SKIP Plattform?

Die Bereitstellung von Entwicklungs- und Data-Science-Umgebungen auf Kubernetes ist oft mit komplexen YAML-Manifesten, RBAC-Konfigurationen, Ingress-Routen und Secret-Management verbunden. 

**SKIP vereinfacht diesen Prozess radikal:**

- **Deklarative Templates**: Anwendungen werden über **KRO (Kube Resource Orchestrator)** als composable Kubernetes-Ressourcen definiert.
- **Benutzerfreundliches Web-Frontend**: Entwickler und Data Scientists können über eine moderne SvelteKit-Oberfläche per Klick vorkonfigurierte Tools starten.
- **Dynamische Formulargenerierung**: Eingabefelder im Frontend werden vollautomatisch aus den OpenAPI-Schemas der Kubernetes-CRDs abgeleitet.
- **Automatisiertes Provisioning**: Authentifizierungs-Token, Storage-Volumes und Secrets werden transparent vom Backend generiert und verwaltet.
- **Integrierte Basis-Dienste**: Vorkonfigurierte Unterstützung für S3-Objektspeicher (MinIO) und KI/LLM-Gateways (LiteLLM).
- **Entwicklerfreundliche Toolchain**: Ein einziges `just create-local` genügt, um einen vollständigen lokalen k3d-Cluster mit allen Diensten und Templates hochzufahren.

---

## 🚀 Schnellstart

Möchtest du die Plattform direkt lokal ausprobieren?

```bash
# 1. Lokalen k3d-Cluster erstellen, KRO booten und Basiskomponenten deployen
just create-local

# 2. Entwicklungsumgebung mit Live-Reload starten
just dev-local
```

Die Dienste sind anschließend erreichbar unter:

- 🌐 **Web-Interface**: [http://localhost:5173](http://localhost:5173) (oder via Ingress [http://localhost:8080](http://localhost:8080))
- ⚙️ **Platform API**: [http://localhost:8000](http://localhost:8000) (oder [http://localhost:8000/docs](http://localhost:8000/docs) für Swagger UI)
- 🪣 **MinIO Console**: [http://localhost:9001](http://localhost:9001)

👉 Ausführliche Schritt-für-Schritt-Anleitung: [Schnellstart-Guide](getting-started/quickstart.md)

---

## 🧭 Dokumentationsstruktur

Die Dokumentation gliedert sich in folgende Hauptbereiche:

```mermaid
graph TD
    A[SKIP Dokumentation] --> B[🚀 Getting Started]
    A --> C[🏗️ Architektur & Konzepte]
    A --> D[🧩 Komponenten]
    A --> E[📦 Templates]
    A --> F[🛠️ Tools & Toolchain]
    A --> G[🚢 Deployment & Betrieb]
    A --> H[📖 Referenz]

    B --> B1[Schnellstart]
    C --> C1[Systemaufbau]
    C --> C2[KRO & CRDs]
    D --> D1[Backend skip-api]
    D --> D2[Frontend skip-web]
    D --> D3[Services: MinIO & LiteLLM]
    E --> E1[Katalog & Übersicht]
    E --> E2[Eigene Templates erstellen]
    F --> F1[Toolchain & Werkzeuge]
    G --> G1[Lokales Deployment]
    H --> H1[Justfile Cheatsheet]
    H --> H2[REST API Referenz]
```

### 📚 Themen im Überblick

- **[Schnellstart](getting-started/quickstart.md)**: Voraussetzungen, Installation und Start der Plattform in wenigen Minuten.
- **[Systemarchitektur](architecture/index.md)**: Schichtenmodell, Datenfluss und Zusammenspiel aller Komponenten.
- **[KRO & CRD Modell](architecture/kro-and-crds.md)**: Wie der Kube Resource Orchestrator und `AppTemplate`-Ressourcen funktionieren.
- **[Backend (`skip-api`)](components/backend.md)**: FastAPI-Backend, Kubernetes Client-Integration und Secret-Provisioning.
- **[Frontend (`skip-web`)](components/frontend.md)**: SvelteKit Web-App, dynamische Formulargenerierung und Dashboard.
- **[Begleitdienste](components/services.md)**: Integrierte Plattform-Dienste wie MinIO und LiteLLM.
- **[Templates](app-templates/index.md)**: Vorhandene Templates (Jupyter, Marimo) und [Anleitung zur Template-Erstellung](app-templates/authoring.md).
- **[Tools & Befehle](tools/index.md)**: Übersicht aller genutzten Werkzeuge sowie ein **[Befehls-Cheatsheet für kubectl, uv, just & kro](tools/commands-guide.md)**.
- **[Lokales Deployment](deployment/local.md)**: Detaillierter Leitfaden für lokale Cluster und Test-Deployments.
- **[Referenz](reference/justfile.md)**: Befehlsreferenz für das `justfile` und die [REST API](reference/api.md).