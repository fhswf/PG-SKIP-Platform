# Deployment der Plattform

Diese Anleitung beschreibt die Einrichtung der lokalen Entwicklungsumgebung sowie das Deployment und den Betrieb der SKIP Plattform auf einem lokalen Kubernetes-Cluster.

---

## Voraussetzungen

Folgende Werkzeuge müssen auf dem Zielsystem installiert sein:

| Werkzeug | Zweck |
| :--- | :--- |
| **Docker** | Container-Laufzeitumgebung für k3d und Image-Builds (`docker info` ohne Fehler) |
| **GNU Make** | Task Runner für Plattform-Befehle (`Makefile`, Version 3.81+) |
| **k3d** | Lokaler Kubernetes-in-Docker-Cluster |
| **kubectl** | Kubernetes-CLI |
| **helm** | Paketmanager für KRO und LiteLLM |
| **skaffold** | Build- und Live-Deployment-Werkzeug |
| **uv** | Python Paket- und Workspace-Manager |
| **Python 3.12+** | Laufzeitumgebung für Backend, Operator, Tests und Linting |
| **Node.js / npm** | Laufzeitumgebung für das SvelteKit-Frontend (optional für lokale Host-Checks) |

!!! note "Plattform-Hinweise"
    Unter macOS stehen die Werkzeuge über Homebrew bereit (`brew install k3d kubectl helm skaffold uv node`; Docker Desktop separat). Unter Linux erfolgt die Installation über die jeweiligen Paketquellen oder GitHub-Releases.

---

## 1. Repository klonen und Workspace einrichten

```bash
git clone <repo-url> PG-SKIP-Platform
cd PG-SKIP-Platform

# Python-Workspace (skip-api, capability-operator, SDK, Plugins, dev- und docs-Abhängigkeiten)
uv sync --all-groups

# Optional: Frontend-Abhängigkeiten für Type-Checks, Prettier und Tests auf dem Host
cd apps/skip-web && npm install && cd ../..
```

!!! warning "Arbeitsverzeichnis"
    Alle `make`-Befehle müssen aus dem Repository-Root ausgeführt werden. Der k3d-Cluster bindet `${PWD}/templates` als Host-Mount in die Nodes ein.

---

## 2. Cluster erstellen und Plattform starten

Ausführen im Repository-Root:

```bash
make init-local
```

Dieses Target führt sechs Schritte sequenziell aus:

1. **`make create-cluster`**: Erstellt den k3d-Cluster `skip-local` (1 Server, 1 Agent) gemäß `deploy/local/k3d-cluster.yaml`, bindet `127.0.0.1:8080` (HTTP) sowie `127.0.0.1:8443` (HTTPS) an den LoadBalancer und mountet `templates/` nach `/templates`.
2. **`make load-env`**: Kopiert `deploy/local/.env.example` nach `deploy/local/.env`, sofern noch nicht vorhanden. Kustomize erzeugt daraus das Secret `platform-env`.
3. **`make bootstrap`**: Installiert KRO via Helm in den Namespace `kro`, wendet die CRDs und ResourceGraphDefinitions aus `deploy/crds/` an und erstellt den Beispiel-Tenant `team-data` aus `deploy/local/bootstrap/`.
4. **`make install-authentik`**: Installiert [Authentik](../infrastructure/tools/authentik.md) als lokale OIDC-Dev-Fixture im Namespace `authentik`. Ein Blueprint legt OIDC-Provider, Gruppen sowie die Testbenutzer `akadmin` und `max.mustermann` an.
5. **`make install-litellm`**: Installiert LiteLLM als lokale Dev-Fixture per Helm im Namespace `litellm` (Modelle `mistral-small` und `mistral-large`). Erfordert einen gesetzten `MISTRAL_API_KEY` in `deploy/local/.env`; andernfalls wird der Schritt übersprungen.
6. **`make dev`**: Startet `skaffold dev`, baut die Images `skip-api`, `skip-web` und `capability-operator`, deployt das Overlay `deploy/local` in den Namespace `platform-system` und streamt die Pod-Logs.

---

## 3. Wiedereinstieg und Live-Entwicklung

Bei bereits bestehendem Cluster genügt zum Starten der Plattformkomponenten:

```bash
make dev
```

Skaffold synchronisiert Änderungen an `apps/skip-api/**/*.py` (uvicorn `--reload`) und `apps/skip-web/src/**` (Vite HMR) direkt in die laufenden Container. Änderungen an `templates/` sind durch den Host-Mount unmittelbar im Backend verfügbar. Änderungen am `capability-operator` lösen einen automatischen Image-Rebuild aus.

`Ctrl-C` beendet Skaffold und entfernt die Deployments aus `platform-system`; der Cluster sowie die Namespaces `authentik`, `litellm`, `kro` und Tenant-Namespaces bleiben erhalten.

---

## 4. Erreichbare Dienste

| Dienst | URL | Beschreibung |
| :--- | :--- | :--- |
| **Web-Oberfläche** | [http://localhost:8080](http://localhost:8080) | SvelteKit-Frontend (`skip-web`) |
| **Backend API** | [http://api.localhost:8080](http://api.localhost:8080) | FastAPI Control Plane (`skip-api`) |
| **Swagger UI** | [http://api.localhost:8080/docs](http://api.localhost:8080/docs) | Interaktive OpenAPI-Dokumentation |
| **Authentik** | [http://auth.localhost:8080](http://auth.localhost:8080) | Identity Provider / SSO (`akadmin`/`AdminPw`, `max.mustermann`/`Start123!`) |

!!! note "Namensauflösung für CLI-Werkzeuge"
    Browser lösen `*.localhost` automatisch auf `127.0.0.1` auf. Für CLI-Werkzeuge wie `curl` kann entweder `127.0.0.1 api.localhost` in `/etc/hosts` hinterlegt oder der Host-Header explizit gesetzt werden: `curl -H 'Host: api.localhost' http://localhost:8080/healthz`.

---

## 5. Cluster-Status prüfen und Lebenszyklus steuern

```bash
make status
```

| Aktion | Befehl | Wirkung |
| :--- | :--- | :--- |
| **Cluster pausieren** | `make stop-local` | Hält die Container des k3d-Clusters an (Zustand bleibt erhalten) |
| **Cluster fortsetzen** | `make start-local` | Startet den pausierten Cluster (danach `make dev` ausführen) |
| **Cluster neu starten** | `make restart-local` | Startet den k3d-Cluster neu |
| **Cluster löschen** | `make delete-local` | Entfernt den lokalen k3d-Cluster vollständig |
| **Cluster zurücksetzen** | `make reset-local` *(oder `make nuke`)* | Löscht den Cluster und richtet ihn vollständig neu ein |
