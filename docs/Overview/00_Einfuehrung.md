# PG-SKIP-Platform: Übersicht und Einführung

## Was ist PG-SKIP-Platform?

PG-SKIP-Platform ist eine **webbasierte Verwaltungs- und Bereitstellungsplattform für Kubernetes-Templates**. Das System ermöglicht es Entwicklern und Operations-Teams, vordefinierte Anwendungs-Templates mit konfigurierbaren Parametern einfach zu verwalten und in Kubernetes-Clustern bereitzustellen.

### Problem und Lösung

**Problem:**
- Manuelle Kubernetes-Manifeste sind fehleranfällig und schwer zu warten
- Wiederverwendbare Konfigurationen sind schwer zu verwalten
- Teams müssen immer wieder die gleiche Konfiguration wiederholen
- Es fehlt eine zentrale Schnittstelle zur Verwaltung und zum Deployment von Templates

**Lösung:**
- Zentrale, wiederverwendbare **Templates** für Anwendungen (z.B. Jupyter-Notebooks, APIs)
- **SDK** für Entwickler zur einfachen Template-Erstellung
- **Web-Interface** zur visuellen Verwaltung von Templates und Deployments
- **REST API** für programmatische Integration
- Automatische **Kubernetes-Integration** mit Skaffold und k3d

## Kernfeatures

### 1. **Template-Management**
- Zentrale Verwaltung von Anwendungs-Templates
- Automatische Erkennung von Templates aus Plugin-Verzeichnissen
- Unterstützung für konfigurierbare Parameter (Pydantic-basiert)
- Templates definieren: Name, Version, Beschreibung, Konfiguration

### 2. **Template-SDK**
- Python-SDK für Template-Entwickler
- Abstraktion der Kubernetes-Komplexität
- **ApplicationSpec**: Zentrale Datenstruktur, die Komponenten und Fähigkeiten beschreibt
- **Komponenten**: Dedizierte Bereitstellungseinheiten (z.B. JupyterNotebook, APIService)
- **Fähigkeiten**: Von der Plattform bereitgestellte Dienste (z.B. LLM-Provider, S3-Speicher)

### 3. **Web-Interface**
- SvelteKit-basierte moderne Benutzeroberfläche
- Template-Verwaltung und Konfiguration
- Deployment-Verwaltung und Monitoring
- Responsive Design für Desktop und Mobile

### 4. **REST API**
- FastAPI-Backend mit strukturierten Endpoints
- Template-Verwaltung (/api/templates)
- Deployment-Verwaltung (/api/deployments)
- Validierung von Template-Konfigurationen

### 5. **Deployment-Optionen**
- **Lokal**: Docker Compose für schnelle Entwicklung
- **Containerisiert**: Docker-Images für alle Komponenten
- **Kubernetes**: Vollständige Orchestrierung mit k3d und Skaffold
- **CI/CD Ready**: Integration mit automatischen Deployment-Pipelines

## Projektstruktur auf einen Blick

```
PG-SKIP-Platform/
├── apps/
│   ├── skip-api/           # FastAPI Backend (Python)
│   └── skip-web/           # SvelteKit Frontend (TypeScript)
├── packages/
│   └── skip-sdk/           # Template SDK (Python)
├── plugins/
│   └── templates/          # Ausführbare Templates (Plugin-Verzeichnis)
│       ├── jupyter-template/
│       └── example-template/
├── k8s/                    # Kubernetes-Manifeste
├── scripts/                # Setup- und Automatisierungsskripts
└── docs/                   # Dokumentation
```

## Technologie-Stack

| Layer | Technologie | Zweck |
|-------|------------|-------|
| **Frontend** | SvelteKit, TypeScript, Tailwind CSS | Moderne Web-UI |
| **Backend** | FastAPI, Python, Pydantic | REST API & Template-Verwaltung |
| **SDK** | Python, Pydantic | Template-Entwicklung |
| **Laufzeit** | Uvicorn, Node.js | Application Server |
| **Containerisierung** | Docker, Docker Compose | Lokale & Cloud-Entwicklung |
| **Orchestrierung** | Kubernetes, k3d, Skaffold | Production & Local Development |
| **Paketmanagement** | uv | Python Dependency Management |

## Schnellstart

### Voraussetzungen
- Docker & Docker Compose
- Python 3.13+
- Node.js 22.18+
- Git

### 1. Projekt klonen und Abhängigkeiten installieren

```bash
cd PG-SKIP-Platform
uv sync                    # Python-Abhängigkeiten
cd apps/skip-web && npm install  # Frontend-Abhängigkeiten
```

### 2. Mit Docker Compose starten

```bash
docker compose up -d
```

**Services:**
- **Frontend:** http://localhost:5173
- **Backend API:** http://localhost:8000
- **API Dokumentation:** http://localhost:8000/docs

### 3. Oder: Lokal ohne Docker entwickeln

```bash
# Terminal 1: Backend starten
uv run --package skip-api uvicorn main:app --app-dir apps/skip-api --reload

# Terminal 2: Frontend starten
cd apps/skip-web && npm run dev
```

### 4. Ein Template erkunden

```bash
# Verfügbare Templates anzeigen
curl http://localhost:8000/api/templates

# Antwort Beispiel:
[
  {
    "id": "jupyter-template",
    "name": "Jupyter Notebook Template",
    "version": "0.1.0",
    "description": "A template for deploying Jupyter notebooks"
  }
]
```

## Architektur-Übersicht

Die Plattform besteht aus **3 Hauptkomponenten**:

```mermaid
graph TB
    subgraph Client["Client Layer"]
        Web["Web-Interface<br/>(SvelteKit)"]
    end
    
    subgraph API["API Layer"]
        FastAPI["FastAPI<br/>Backend"]
        Service["Template<br/>Service"]
        Provider["Template<br/>Provider"]
    end
    
    subgraph Data["Storage & Plugins"]
        Repo["Template<br/>Repository"]
        Plugins["Template<br/>Plugins"]
    end
    
    subgraph SDK["SDK & Development"]
        PySDK["Template SDK<br/>(Python)"]
        AppSpec["ApplicationSpec<br/>Definition"]
    end
    
    Web -->|REST Requests| FastAPI
    FastAPI -->|orchestrates| Service
    Service -->|reads from| Provider
    Service -->|stores in| Repo
    Provider -->|discovers| Plugins
    Plugins -->|use| PySDK
    PySDK -->|defines| AppSpec

    style Web fill:#0ea5e9
    style FastAPI fill:#3b82f6
    style Service fill:#6366f1
    style PySDK fill:#8b5cf6
```

## Die 5 Phasen des Template-Lifecycle

1. **Discovery**: Templates werden vom `DirectoryTemplateProvider` automatisch aus dem `/plugins/templates`-Verzeichnis erkannt
2. **Loading**: Templates werden in der `InMemoryTemplateRepository` gespeichert
3. **Configuration**: Benutzer konfiguriert das Template über die Web-UI oder API
4. **Validation**: Pydantic-Modelle validieren die Eingabe
5. **Build & Deploy**: Template erzeugt eine `ApplicationSpec`, die als Kubernetes-Manifest deployed wird

## Entwickler-Einstiegspunkte

| Rolle | Aufgabe | Dokumentation |
|------|--------|----------------|
| **Backend-Entwickler** | API erweitern, Services hinzufügen | [Backend API](03_Backend_API.md) |
| **Frontend-Entwickler** | UI verbessern, neue Features | [Frontend Web](04_Frontend_Web.md) |
| **Template-Entwickler** | Neue Templates erstellen | [SDK & Templates](05_SDK_Templates.md) |
| **DevOps/Infrastructure** | Deployment & Kubernetes | [Deployment Guide](06_Deployment.md) |
| **Alle** | Entwicklungs-Workflow | [Entwicklung](07_Entwicklung.md) |

## Nächste Schritte

- **Systemverständnis**: Siehe [Architektur-Details](01_Architektur.md)
- **Schnelle lokale Entwicklung**: Siehe [Deployment Guide](06_Deployment.md)
- **Eigenes Template erstellen**: Siehe [SDK & Templates](05_SDK_Templates.md)
- **Technische Begriffe**: Siehe [Glossar](08_Glossar.md)

## Links und Ressourcen

- **PyPI - uv Documentation**: https://docs.astral.sh/uv/
- **FastAPI Documentation**: https://fastapi.tiangolo.com/
- **SvelteKit Documentation**: https://svelte.dev/docs/kit
- **Kubernetes Documentation**: https://kubernetes.io/docs/
- **Skaffold Documentation**: https://skaffold.dev/docs/

---

**Letzte Aktualisierung:** 2026-06-15  
**Version:** 0.1.0  
**Status:** Übersicht und Einfuehrung
