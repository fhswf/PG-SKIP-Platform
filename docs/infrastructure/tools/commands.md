# Entwickler-Befehle & Make-Targets

Referenz für die `Makefile`-Targets sowie häufig genutzte CLI-Befehle für `kubectl`, `uv`, `kro`, `k3d` und `skaffold`. Alle `make`-Targets müssen aus dem Repository-Root ausgeführt werden.

---

## 1. Make-Targets

### Code-Qualität

| Target | Beschreibung |
| :--- | :--- |
| `make lint` | `ruff check` über alle Python-Pakete |
| `make test` | `pytest` für `apps/skip-api`, `apps/capability-operator`, SDK und Plugins |
| `make check` | `lint` und `test` kombiniert (entspricht der Python-CI) |
| `make render` | Rendert das lokale Kustomize-Overlay `deploy/local` zur Fehlersuche |

### Lokaler Cluster & Betrieb

| Target | Beschreibung |
| :--- | :--- |
| `make init-local` | Vollständiges Setup: `create-cluster` + `load-env` + `bootstrap` + `install-authentik` + `install-litellm` + `dev` |
| `make reset-local` (`make nuke`) | Cluster löschen und vollständig neu aufbauen |
| `make create-cluster` | k3d-Cluster `skip-local` gemäß `deploy/local/k3d-cluster.yaml` erstellen |
| `make load-env` | `deploy/local/.env` aus `.env.example` anlegen, falls nicht vorhanden |
| `make bootstrap` | KRO per Helm installieren, `deploy/crds/` und `deploy/local/bootstrap/` anwenden |
| `make install-authentik` | Authentik-Dev-Fixture in den Namespace `authentik` installieren |
| `make install-litellm` | LiteLLM-Dev-Fixture per Helm in den Namespace `litellm` installieren (erfordert `MISTRAL_API_KEY`) |
| `make dev` | `skaffold dev`: Images bauen, `deploy/local` deployen, Live-Sync aktivieren |
| `make start-local` / `stop-local` / `restart-local` | k3d-Cluster starten, pausieren oder neu starten |
| `make delete-local` | k3d-Cluster löschen |
| `make status` | KRO-Pods, RGDs, Authentik-, LiteLLM-Pods und CapabilityClaims anzeigen |

### Dokumentation

| Target | Beschreibung |
| :--- | :--- |
| `make docs-start` | Startet den MkDocs-Server unter `http://127.0.0.1:8001` |
| `make docs-stop` | Beendet den MkDocs-Server |
| `make docs-clean` | Beendet den MkDocs-Server und löscht `site/` |

---

## 2. `kubectl` – Cluster-Inspektion

```bash
# Pod-Status in allen oder spezifischen Namespaces
kubectl get pods -A
kubectl get pods -n platform-system
kubectl get pods -n kro
kubectl get pods -n team-data

# CapabilityClaims prüfen
kubectl get claims -A

# Live-Logs der Plattformkomponenten
kubectl logs -n platform-system deploy/platform-backend -f
kubectl logs -n platform-system deploy/skip-web -f
kubectl logs -n platform-system deploy/capability-operator -f
kubectl logs -n kro deploy/kro -f

# Detailanalyse und Container-Shell
kubectl describe pod <pod-name> -n <namespace>
kubectl exec -it <pod-name> -n <namespace> -- /bin/sh
```

---

## 3. `uv` – Python-Workspace

```bash
# Alle Workspace-Abhängigkeiten inklusive dev- und docs-Gruppe installieren
uv sync --all-groups

# Nur Dokumentations-Abhängigkeiten synchronisieren
uv sync --group docs

# Lint, Formatierung und Tests manuell ausführen
uv run --group dev ruff check apps
uv run --group dev ruff format apps
uv run --group dev pytest apps/skip-api apps/capability-operator packages/skip-capability-sdk plugins/capabilities

# Backend lokal außerhalb des Clusters starten (Kubeconfig zeigt auf k3d-skip-local)
TEMPLATES_DIR=templates uv run --package skip-api uvicorn main:app --app-dir apps/skip-api --reload

# Dokumentation manuell bauen oder lokal ausliefern
uv run --group docs mkdocs build
uv run --group docs mkdocs serve -a 127.0.0.1:8001
```

---

## 4. `kro` – ResourceGraphDefinitions & Instanzen

```bash
# Registrierte ResourceGraphDefinitions anzeigen und inspizieren
kubectl get rgd
kubectl describe rgd application

# Application-Instanzen im Namespace prüfen
kubectl get applications.kro.run -n team-data
kubectl describe applications.kro.run <app>-<komponente> -n team-data

# Alle erzeugten Ressourcen einer App-Instanz anzeigen
kubectl get all,pvc -n team-data -l app.kubernetes.io/part-of=<app-name>

# Katalog im Backend neu einlesen
curl -X POST -H 'X-User: dev@skip.de' http://api.localhost:8080/api/templates/reload
```

---

## 5. `k3d` & `skaffold`

```bash
# k3d Cluster-Verwaltung
k3d cluster list
k3d image import <image-name>:latest -c skip-local
k3d kubeconfig merge skip-local --set-current

# Skaffold-Operationen
skaffold run
skaffold dev
skaffold build --cache-artifacts=false
skaffold delete
```
