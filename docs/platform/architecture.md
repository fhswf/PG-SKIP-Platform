# Systemarchitektur & Diagramme

Die SKIP Plattform folgt einer entkoppelten Control-Plane-Architektur: Endnutzer interagieren ausschließlich über das Web-Frontend (`skip-web`) und die REST-API (`skip-api`), während Kubernetes und der **Kube Resource Orchestrator (KRO)** die Orchestrierung der Zielressourcen übernehmen.

---

## Laufzeitsicht

![Cluster-Übersicht](diagrams/cluster.png)

Im lokalen Cluster (`skip-local`) routet Traefik Anfragen anhand des Host-Headers auf die jeweiligen Services (`localhost` auf `skip-web`, `api.localhost` auf `skip-api`, `auth.localhost` auf Authentik).

| Komponente | Namespace | Aufgabe |
| :--- | :--- | :--- |
| **`skip-web`** (SvelteKit) | `platform-system` | Template-Katalog, dynamische Deploy-Formulare, App-Übersicht, Storage-UI, Teams |
| **`skip-api`** (FastAPI) | `platform-system` | Control Plane; einzige Komponente mit Kubernetes-Rechten zum Erstellen von Instanzen und Claims |
| **`capability-operator`** (Kopf) | `platform-system` | Verarbeitet `CapabilityClaim`-Ressourcen über Plugins (`llm-access`, `vector-db`) |
| **Authentik** | `authentik` | Identity Provider (OIDC); stellt JWTs aus und verwaltet App-Gruppen sowie Teams |
| **LiteLLM / MinIO / Qdrant** | Shared Services | Externe Plattformdienste (LLM-Gateway, S3-Objektspeicher, Vektordatenbank) |
| **KRO-Controller** | `kro` | Reconciled `Application`-CRs zu `Deployment`, `Service`, `PVC`, `Ingress` und `ServiceAccount` |
| **App-Instanzen** | `user-*` / `team-*` | Isolierte, von Benutzern deployte Anwendungsinstanzen |

Endnutzer besitzen keine direkten Kubernetes-API-Rechte; jede Cluster-Operation wird autorisiert über `skip-api` (ServiceAccount `platform-backend`) ausgeführt.

---

## Architekturdiagramme

Die folgenden Diagramme werden mit Python (`diagrams`) aus dem Anwendungsmodell erzeugt.

### 1. Systemkontext

Benutzer verwenden SKIP zur Bereitstellung von Anwendungen sowie zur Verwaltung von Dateien und Teams. Authentik, Objektspeicher und LiteLLM liefern gemeinsame Plattformdienste.

![Systemkontext](diagrams/01-context.svg)

[PNG herunterladen](diagrams/01-context.png)

### 2. Laufzeitkomponenten

`skip-api` liest Templates aus dem Dateisystem oder aus Git-Snapshots und verwaltet `Application`- und `CapabilityClaim`-Ressourcen über die Kubernetes-API. KRO und der `capability-operator` übernehmen die asynchrone Reconciliation.

![Laufzeitkomponenten](diagrams/02-runtime.svg)

[PNG herunterladen](diagrams/02-runtime.png)

### 3. Deployment einer Anwendung

Jede Komponente eines `AppTemplate` wird in eine generische `Application`-Instanz übersetzt; angeforderte Capabilities werden als `CapabilityClaim`s angelegt. Vor dem Erzeugen prüft `skip-api` alle Instanzen per Kubernetes Dry-Run.

![Deployment](diagrams/03-deployment.svg)

[PNG herunterladen](diagrams/03-deployment.png)

### 4. Capability-Lifecycle

Der `capability-operator` lädt Plugins über die Entry-Point-Gruppe `skip.capabilities`. Das `llm-access`-Plugin provisioniert einen virtuellen LiteLLM-Key pro Claim und schreibt Endpunkt und Key in ein Secret im App-Namespace. Beim Löschen des Claims wird der Key widerrufen.

![Capability-Lifecycle](diagrams/04-capabilities.svg)

[PNG herunterladen](diagrams/04-capabilities.png)

### 5. Dateizugriff und Freigaben

`skip-api` prüft Home-Präfixe (`home/<username>/`) und Freigaben (`_shares/`) und stellt zeitlich begrenzte AWS SigV4 Presigned URLs aus. Up- und Downloads laufen direkt zwischen Browser und S3-Endpunkt.

![Dateizugriff](diagrams/05-storage.svg)

[PNG herunterladen](diagrams/05-storage.png)

---

## Diagramme aktualisieren

Voraussetzungen: Python 3.10+, `uv` und Graphviz (`dot` im `PATH`). Ausführung im Repository-Root:

```bash
uv run docs/platform/diagrams/platform_diagrams.py
```
