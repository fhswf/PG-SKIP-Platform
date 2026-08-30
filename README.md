# SKIP Platform Layer

Self-Service-Plattform, mit der Nutzer aus einem Katalog ein App-Template
(z. B. Jupyter, marimo, Open WebUI) auswählen, konfigurieren und in ihrem
Team-Namespace deployen. Die Orchestrierung übernimmt Kubernetes zusammen mit
[KRO](https://kro.run); die Plattform selbst besteht aus einem FastAPI-Backend
(`skip-api`), einem SvelteKit-Frontend (`skip-web`) und den Templates.

Dieses README beschreibt, wie man die **lokale Entwicklungsumgebung** aufbaut.
Die Architektur ist unter [`docs/architecture/`](docs/architecture/index.md)
dokumentiert.

---

## 1. Voraussetzungen

Die gesamte Plattform läuft lokal in einem [k3d](https://k3d.io)-Cluster
(Kubernetes in Docker). Folgende Werkzeuge müssen installiert sein:

| Tool | Wofür | Version (getestet) |
| --- | --- | --- |
| [Docker](https://docs.docker.com/get-docker/) | Container-Runtime für k3d und Image-Builds | 24+ |
| [k3d](https://k3d.io/#installation) | Lokaler Kubernetes-Cluster | 5.9 |
| [kubectl](https://kubernetes.io/docs/tasks/tools/) | Kubernetes-CLI | aktuell |
| [Helm](https://helm.sh/docs/intro/install/) | Installiert den KRO-Controller | 3.x |
| [Skaffold](https://skaffold.dev/docs/install/) | Dev-Loop: Images bauen, deployen, Code live syncen | 2.x |
| [uv](https://docs.astral.sh/uv/getting-started/installation/) | Python-Workspace und Dependencies | 0.7+ |
| GNU Make | Task-Runner (`Makefile`) | 3.81+ (macOS-Standard reicht) |
| Python | Backend | 3.12+ (Image nutzt 3.13) |
| Node.js + npm | Frontend (nur für IDE-Support, Lint und Tests auf dem Host nötig) | 22.18 |

Installation auf macOS mit Homebrew:

```sh
brew install k3d kubectl helm skaffold uv node   # make bringt macOS (Xcode CLT) mit
# Docker Desktop separat installieren: https://docs.docker.com/desktop/
```

Unter Linux jeweils die verlinkten Installationsanleitungen befolgen. Docker
muss laufen, bevor es weitergeht (`docker info` darf keinen Fehler liefern).

---

## 2. Repository-Struktur

```
PG-SKIP-Platform/
├── apps/
│   ├── skip-api/          Backend (Python/FastAPI) – einzige Komponente mit K8s-Rechten
│   └── skip-web/          Frontend (TypeScript/SvelteKit)
├── packages/
│   ├── skip-template/     Template-Modell (Pydantic)
│   ├── skip-cli/          `skip template validate|render`
│   ├── skip-common/       Geteilter Code
│   └── skip-controller/   LiteLLM-Key-Controller (Kopf)
├── templates/             App-Templates (jupyter, marimo, openwebui) – wird in den Cluster gemountet
├── infra/
│   ├── k3d/cluster.yaml   Cluster-Definition (Ports, Volumes)
│   ├── bootstrap/         CRDs, RBAC, Namespaces – einmalig per `make bootstrap`
│   └── deploy/            Kustomize: base, platform/, services/, overlays/{local,prod}
├── docs/                  MkDocs-Dokumentation
├── skaffold.yaml          Dev-Loop-Konfiguration
├── Makefile               Alle Kommandos (`make help`)
└── pyproject.toml         uv-Workspace-Root
```

---

## 3. Umgebung aufbauen

### Schritt 1: Repository klonen

```sh
git clone <repo-url> PG-SKIP-Platform
cd PG-SKIP-Platform
```

> **Wichtig:** Alle `make`-Kommandos aus dem Repository-Root ausführen. Der
> k3d-Cluster mountet `${PWD}/templates` in die Nodes – aus einem anderen
> Verzeichnis gestartet, findet das Backend keine Templates.

### Schritt 2: Python-Workspace einrichten

```sh
uv sync --all-groups
```

Legt `.venv/` an und installiert `skip-api` sowie die `dev`- (pytest, ruff,
httpx) und `docs`-Gruppe (mkdocs). Das ist für Tests, Linting und
IDE-Support auf dem Host nötig; im Cluster baut Skaffold ein eigenes Image.

### Schritt 3: Frontend-Dependencies (optional)

Nur nötig, wenn man Type-Checks, Prettier oder Tests des Frontends auf dem
Host ausführen will. Im Cluster läuft `npm run dev` im Container.

```sh
cd apps/skip-web && npm install && cd ../..
```

### Schritt 4: Cluster erstellen, bootstrappen und starten

```sh
make init-local
```

Das ist der Einstiegspunkt und fasst folgende Targets zusammen:

1. **`make create-cluster`** – erstellt den k3d-Cluster `skip-local`
   (1 Server, 1 Agent) laut `infra/k3d/cluster.yaml`. Der Loadbalancer wird auf
   `127.0.0.1:8080` (HTTP) und `127.0.0.1:8443` (HTTPS) gebunden,
   `templates/` wird als `/templates` in alle Nodes gemountet.
2. **`make install-services`** – kopiert
   `infra/deploy/overlays/local/.env.example` nach `.env`, falls noch nicht
   vorhanden. Die Datei ist gitignored und wird von Kustomize zum Secret
   `platform-env` (LiteLLM-Keys, MinIO-Credentials, `API_URL`) gemacht.
3. **`make bootstrap`** – installiert den KRO-Controller per Helm in den
   Namespace `kro`, legt RBAC (ServiceAccount `platform-backend`, Namespaces
   `platform-system` und Tenant `team-data`) und die CRDs/ResourceGraph-
   Definitionen aus `infra/bootstrap/` an.
4. **`make dev`** – startet `skaffold dev` (siehe Abschnitt 5).

Der erste Lauf dauert einige Minuten (Images werden gebaut, Helm-Chart und
Base-Images werden geladen). Skaffold läuft danach im Vordergrund und streamt
die Logs aller Pods.

### Schritt 5: Prüfen, ob alles läuft

In einem zweiten Terminal:

```sh
make status                       # KRO-Pods und ResourceGraphDefinitions
kubectl get pods -n platform-system
curl http://api.localhost:8080/healthz    # -> {"status":"ok"}
```

| Komponente | URL |
| --- | --- |
| Frontend | http://localhost:8080 |
| Backend API | http://api.localhost:8080 |
| Swagger UI | http://api.localhost:8080/docs |

Das Routing übernimmt Traefik (in k3d enthalten) über die Ingress-Regeln in
`infra/deploy/overlays/local/ingress.yaml`: Host `localhost` → `skip-web`,
Host `api.localhost` → `platform-backend`.

---

## 4. Konfiguration

`infra/deploy/overlays/local/.env` (aus `.env.example` erzeugt):

| Variable | Default | Bedeutung |
| --- | --- | --- |
| `SKIP_ENV` | `local` | Umgebungskennung |
| `LOG_LEVEL` | `debug` | Log-Level |
| `API_URL` | `http://platform-backend` | Backend-URL aus Sicht des Frontend-Containers (Cluster-DNS) |
| `ALLOWED_NAMESPACES` | `team-data` | Namespaces, in die das Backend deployen darf |
| `LITELLM_BASE_URL` / `LITELLM_API_KEY` / `LITELLM_MASTER_KEY` | lokale Dummy-Werte | LLM-Gateway |
| `MINIO_ROOT_USER` / `MINIO_ROOT_PASSWORD` | `minioadmin` | Objektspeicher |

Änderungen an `.env` greifen beim nächsten Skaffold-Deploy (Ctrl-C und
`make dev`), da Kustomize das Secret neu generiert.

Das Backend bekommt im lokalen Overlay zusätzlich `TEMPLATES_DIR=/templates`
(Host-Mount) und läuft mit `uvicorn --reload`
(`infra/deploy/overlays/local/api-reload-patch.yaml`).

---

## 5. Täglicher Entwicklungs-Loop

```sh
make dev        # Wiedereinstieg, wenn der Cluster schon existiert
```

`skaffold dev` baut die Images `skip-api` (Kontext: Repo-Root) und `skip-web`
(Kontext: `apps/skip-web`), deployt `infra/deploy/overlays/local` und
beobachtet danach das Dateisystem:

- **Python** (`apps/skip-api/**/*.py`, `packages/**/*.py`) wird per File-Sync
  direkt in den laufenden Container kopiert; uvicorn lädt dank `--reload`
  neu. Kein Image-Rebuild.
- **Frontend** (`apps/skip-web/src/**`, `static/**`) wird ebenfalls gesynct;
  Vite macht Hot Module Replacement.
- **Templates** (`templates/`) sind als Host-Volume gemountet – Änderungen sind
  sofort im Backend sichtbar.
- Änderungen an `Dockerfile`, `pyproject.toml`/`uv.lock` oder `package.json`
  lösen einen Image-Rebuild und Redeploy aus.
- Änderungen an Manifesten unter `infra/deploy/` werden neu applied.

**Ctrl-C** beendet Skaffold und räumt die Deployments aus dem Cluster; der
Cluster selbst bleibt bestehen.

Cluster-Lifecycle:

```sh
make stop-local      # Cluster anhalten (z. B. Feierabend), Zustand bleibt erhalten
make start-local     # Cluster wieder starten, danach `make dev`
make restart-local
make reset-local     # Cluster löschen und komplett neu aufsetzen (= make nuke)
make delete-local    # Cluster löschen
```

Nützliche kubectl-Befehle:

```sh
kubectl get pods -A
kubectl logs -n platform-system deploy/platform-backend -f
kubectl logs -n kro deploy/kro -f
kubectl get resourcegraphdefinitions
kubectl get apptemplates -A
```

---

## 6. Tests, Linting, Formatierung

Backend (aus dem Repo-Root):

```sh
uv run --group dev pytest apps/skip-api        # Tests
uv run --group dev ruff check apps/skip-api packages
uv run --group dev ruff format apps/skip-api packages
```

Die Tests laden die echten Templates aus `templates/` und brauchen keinen
laufenden Cluster.

Frontend (`apps/skip-web`, nach `npm install`):

```sh
npm run check       # svelte-check / TypeScript
npm run lint        # prettier --check
npm run format      # prettier --write
npm run test:unit   # vitest
npm run test:e2e    # playwright (installiert Browser beim ersten Lauf)
```

---

## 7. Templates entwickeln

Jedes Template liegt als Verzeichnis unter `templates/<name>/` mit
`template.yaml` (Katalog-Metadaten, Konfigurations-Schema, Capabilities) und
ggf. `rgd.yaml` (ResourceGraphDefinition) sowie `image/` (eigenes Docker-Image).
Das Modell ist in [`docs/architecture/template-model.md`](docs/architecture/template-model.md)
beschrieben.

Da `templates/` in den Cluster gemountet ist, braucht das Backend für neue
oder geänderte Templates keinen Neustart. Alle API-Endpunkte außer `/healthz`
erwarten einen `X-User`-Header (die Web-UI setzt ihn automatisch):

```sh
# Katalog neu einlesen und anzeigen
curl -X POST -H 'X-User: dev@skip.de' http://api.localhost:8080/api/templates/reload
curl -H 'X-User: dev@skip.de' http://api.localhost:8080/api/templates
```

Ob ein Template korrekt geparst wird, prüft auch der Backend-Test
`uv run --group dev pytest apps/skip-api`, der die echten Templates lädt.

Die `skip`-CLI (`packages/skip-cli`, `skip template validate|render`) ist noch
nicht in den uv-Workspace eingebunden und aktuell nicht lauffähig – siehe
[`packages/skip-cli/README.md`](packages/skip-cli/README.md).

---

## 8. Dokumentation

```sh
make docs-start     # MkDocs auf http://127.0.0.1:8001
make docs-stop
make docs-clean     # stoppt und löscht site/
```

Die Doku unter `docs/` wird bei Push auf `main` per GitHub Actions nach
GitHub Pages veröffentlicht.

---

## 9. Troubleshooting

**`api.localhost` wird nicht aufgelöst (curl, Python-Clients).**
Browser lösen `*.localhost` automatisch auf `127.0.0.1` auf, viele CLI-Tools
nicht. Entweder einen Eintrag in `/etc/hosts` anlegen
(`127.0.0.1 api.localhost`) oder curl mit Host-Header aufrufen:
`curl -H 'Host: api.localhost' http://localhost:8080/healthz`.

**Port 8080 oder 8443 ist belegt.**
`k3d cluster create` schlägt fehl. Entweder den blockierenden Prozess beenden
(`lsof -i :8080`) oder die Ports in `infra/k3d/cluster.yaml` ändern – dann auch
`API_URL` in `apps/skip-web/.env` anpassen.

**Skaffold bricht mit Kustomize-Fehler ab.**
`kubectl kustomize infra/deploy/overlays/local` zeigt die genaue Ursache. Häufig
fehlt die `.env` (`make load-env`) oder ein in `infra/deploy/base/kustomization.yaml`
referenziertes Verzeichnis ist leer.

**Backend-Pod startet nicht / CrashLoopBackOff.**
`kubectl logs -n platform-system deploy/platform-backend`. Typisch: Bootstrap
wurde nicht ausgeführt (CRDs fehlen) → `make bootstrap` nachholen.

**Backend findet keine Templates.**
Cluster wurde nicht aus dem Repo-Root erstellt, daher zeigt der Mount ins
Leere. `make reset-local` aus dem Repo-Root.

**Images werden nicht aktualisiert.**
Skaffold taggt lokal mit `:dev` und pusht nicht (`push: false`); das Image
landet direkt in den k3d-Nodes. Bei Zweifeln `make dev` neu starten oder
`skaffold build --cache-artifacts=false`.

**Docker läuft nicht.**
k3d und Skaffold brauchen einen laufenden Docker-Daemon (`docker info`).

**Alles kaputt.**
`make nuke` löscht den Cluster und baut ihn von Grund auf neu.

---

## 10. Weiterführende Dokumentation

- [Architektur-Überblick](docs/architecture/index.md)
- [Deploy-Ablauf](docs/architecture/deployment-flow.md)
- [Template-Modell](docs/architecture/template-model.md)
- [skip-cli](packages/skip-cli/README.md)
- [LiteLLM-Controller](packages/skip-controller/README.md)
