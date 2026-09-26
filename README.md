# SKIP Platform Layer

Self-Service-Plattform, mit der Nutzer aus einem Katalog ein App-Template
(z. B. Jupyter, marimo, Open WebUI) auswählen, konfigurieren und in ihrem
Team-Namespace deployen. Die Orchestrierung übernimmt Kubernetes zusammen mit
[KRO](https://kro.run); die Plattform selbst besteht aus einem FastAPI-Backend
(`skip-api`), einem SvelteKit-Frontend (`skip-web`), einem Kopf-Operator für
Plattform-Capabilities (`capability-operator`) und den Templates.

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

Das Repository verantwortet, **was die Plattform zum Betrieb braucht**: Code,
Images, Kubernetes-Verträge (CRDs, RBAC, RGDs) und den lokalen Dev-Loop.
**Wo und wie** sie produktiv betrieben wird (Cluster, Namespaces, Ingress/TLS,
Shared Services wie MinIO und LiteLLM, Prod-Overlays), liegt im
Infrastruktur-Repository – siehe
[`docs/architecture/repository-boundary.md`](docs/architecture/repository-boundary.md).

```
PG-SKIP-Platform/
├── apps/
│   ├── skip-api/              Backend (Python/FastAPI) – legt App-Instanzen im Cluster an
│   ├── skip-web/              Frontend (TypeScript/SvelteKit)
│   └── capability-operator/   Kopf-Operator: provisioniert CapabilityClaims über Plugins
├── packages/
│   └── skip-capability-sdk/   Schnittstelle für Capability-Plugins (Claim, Binding, Capability)
├── plugins/
│   └── capabilities/          Capability-Plugins, z. B. `litellm` (`llm-access`)
├── templates/                 App-Templates (jupyter, marimo, openwebui, …) – wird in den Cluster gemountet
├── deploy/
│   ├── skip-api/              Umgebungsneutrale Manifeste + RBAC (Kustomize-Komponente)
│   ├── skip-web/              Umgebungsneutrale Manifeste
│   ├── capability-operator/   Deployment + RBAC des Operators
│   ├── crds/                  Application-RGD (KRO) und CapabilityClaim-CRD – per `make bootstrap`
│   └── local/                 Lokaler Dev-Loop: Kustomize-Overlay, Ingress, k3d-Config, Tenant-Fixture, .env
├── docs/                      MkDocs-Dokumentation (`make docs-start`)
├── .github/workflows/         Image-Builds, Python-CI, Template-CI, Docs-Deployment
├── skaffold.yaml              Dev-Loop: baut die drei Images und deployt `deploy/local`
├── Makefile                   Alle Kommandos (`make help`)
└── pyproject.toml             uv-Workspace-Root (Members: apps/*, packages/skip-capability-sdk, plugins/capabilities/*)
```

Faustregel: `apps/<name>/` enthält Quellcode und Dockerfile einer Komponente,
`deploy/<name>/` ihre Manifeste; `skaffold.yaml` und die CI-Matrix führen sie
unter demselben Namen.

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

Legt `.venv/` an und installiert `skip-api`, `capability-operator`, das
Capability-SDK und die Capability-Plugins sowie die
`dev`- (pytest, ruff, httpx) und `docs`-Gruppe (mkdocs). Das ist für Tests, Linting und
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
   (1 Server, 1 Agent) laut `deploy/local/k3d-cluster.yaml`. Der Loadbalancer
   wird auf `127.0.0.1:8080` (HTTP) und `127.0.0.1:8443` (HTTPS) gebunden,
   `templates/` wird als `/templates` in alle Nodes gemountet.
2. **`make load-env`** – kopiert `deploy/local/.env.example` nach `.env`,
   falls noch nicht vorhanden. Die Datei ist gitignored und wird von Kustomize
   zum Secret `platform-env` (LiteLLM-Zugang, `API_URL`) gemacht.
3. **`make bootstrap`** – installiert den KRO-Controller per Helm in den
   Namespace `kro`, wendet die CRDs/ResourceGraphDefinitionen aus
   `deploy/crds/` an (Application-RGD, CapabilityClaim-CRD) und legt den
   lokalen Beispiel-Tenant `team-data` aus `deploy/local/bootstrap/` an.
4. **`make install-authentik`** – installiert Authentik (OIDC-Identity-Provider)
   aus `deploy/local/dependencies/authentik/` in den Namespace `authentik`.
   Secrets, OIDC-Client und API-Token kommen aus `.env`; ein Blueprint legt
   Provider, Gruppen und die Testbenutzer `akadmin`/`AdminPw` und
   `max.mustermann`/`Start123!` automatisch an.
5. **`make install-litellm`** – installiert LiteLLM per Helm
   (`oci://ghcr.io/berriai/litellm-helm`, Werte in
   `deploy/local/dependencies/litellm/values.yaml`) in den Namespace `litellm`,
   inklusive Standalone-Postgres für virtuelle Keys. Master-Key und
   `MISTRAL_API_KEY` kommen aus `.env`. Ist `MISTRAL_API_KEY` leer, wird der
   Schritt mit Hinweis übersprungen.
6. **`make dev`** – startet `skaffold dev` (siehe Abschnitt 5). Namespace
   `platform-system`, RBAC und die drei Deployments kommen aus `deploy/local`.

Der erste Lauf dauert einige Minuten (Images werden gebaut, Helm-Chart und
Base-Images werden geladen). Skaffold läuft danach im Vordergrund und streamt
die Logs aller Pods.

### Schritt 5: Prüfen, ob alles läuft

In einem zweiten Terminal:

```sh
make status                       # KRO-Pods, ResourceGraphDefinitions, CapabilityClaims
kubectl get pods -n platform-system       # platform-backend, skip-web, capability-operator
curl http://api.localhost:8080/healthz    # -> {"status":"ok"}
```

| Komponente | URL |
| --- | --- |
| Frontend | http://localhost:8080 |
| Backend API | http://api.localhost:8080 |
| Swagger UI | http://api.localhost:8080/docs |
| Authentik | http://auth.localhost:8080 (Login: `akadmin` / `AdminPw`) |
| Deployte Apps | http://`<app>`.`<namespace>`.apps.localhost:8080 (Button „Öffnen“ in der UI) |

Das Routing übernimmt Traefik (in k3d enthalten) über die Ingress-Regeln in
`deploy/local/ingress.yaml`: Host `localhost` → `skip-web`,
Host `api.localhost` → `platform-backend`; `auth.localhost` → `authentik-server`
(Ingress der Dev-Fixture in `deploy/local/dependencies/authentik/ingress.yaml`).

---

## 4. Konfiguration

`deploy/local/.env` (aus `.env.example` erzeugt):

| Variable | Default | Bedeutung |
| --- | --- | --- |
| `SKIP_ENV` | `local` | Umgebungskennung |
| `LOG_LEVEL` | `debug` | Log-Level |
| `API_URL` | `http://platform-backend` | Backend-URL aus Sicht des Frontend-Containers (Cluster-DNS) |
| `ALLOWED_NAMESPACES` | `team-data` | Namespaces, in die das Backend deployen darf |
| `APPS_DOMAIN`, `APPS_INGRESS_CLASS` | `apps.localhost`, `traefik` | Host-Suffix und Ingress-Klasse der App-URLs (`<app>.<namespace>.<domain>`) |
| `APPS_SCHEME`, `APPS_PUBLIC_PORT` | `http`, `8080` | Nur für die angezeigte URL |
| `LITELLM_BASE_URL` | `http://litellm.litellm.svc.cluster.local:4000` | Lokale LiteLLM-Fixture; nutzt der `capability-operator`, um virtuelle Keys anzulegen |
| `LITELLM_MASTER_KEY` | `sk-local-dev` | Master-Key; wird beim `make install-litellm` auch an LiteLLM übergeben |
| `LITELLM_API_KEY` | lokaler Dummy-Wert | Wird an das Frontend durchgereicht |
| `AUTHENTIK_SECRET_KEY`, `AUTHENTIK_POSTGRES_PASSWORD` | lokale Dummy-Werte | Secrets der Authentik-Fixture (Secret `authentik-env`) |
| `AUTHENTIK_API_URL`, `AUTHENTIK_API_TOKEN` | Cluster-DNS, Blueprint-Token | REST-API, über die `skip-api` App-Gruppen und Mitglieder verwaltet |
| `OIDC_ISSUER_URL`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET` | Ingress-URL, Blueprint-Werte | OIDC-Client `SKIP Platform` für `skip-web` (Login) und `skip-api` (Token-Prüfung) |
| `OIDC_JWKS_URL`, `OIDC_TOKEN_URL` | Cluster-DNS | Serverseitige Endpunkte (JWKS für das Backend, Token-Tausch für das Frontend) |
| `AUTH_DIRECT_REDIRECT` | `false` | `true` leitet direkt zu Authentik statt auf die SKIP-Login-Seite |
| `MISTRAL_API_KEY` | leer | Provider-Key für die Modelle `mistral-small`/`mistral-large` der lokalen LiteLLM-Fixture (Pflicht für `make install-litellm`) |

Änderungen an `LITELLM_MASTER_KEY` oder `MISTRAL_API_KEY` erfordern
`make install-litellm` erneut (aktualisiert Secret und Helm-Release);
Änderungen an `AUTHENTIK_*`/`OIDC_CLIENT_*` entsprechend `make install-authentik`.

Änderungen an `.env` greifen beim nächsten Skaffold-Deploy (Ctrl-C und
`make dev`), da Kustomize das Secret neu generiert.

Das Backend bekommt im lokalen Overlay zusätzlich `TEMPLATES_DIR=/templates`
(Host-Mount) und läuft mit `uvicorn --reload`
(`deploy/local/api-reload-patch.yaml`).

---

## 5. Täglicher Entwicklungs-Loop

```sh
make dev        # Wiedereinstieg, wenn der Cluster schon existiert
```

`skaffold dev` baut die Images `skip-api` und `capability-operator` (Kontext:
Repo-Root) sowie `skip-web` (Kontext: `apps/skip-web`), deployt `deploy/local`
und beobachtet danach das Dateisystem:

- **Python** (`apps/skip-api/**/*.py`) wird per File-Sync
  direkt in den laufenden Container kopiert; uvicorn lädt dank `--reload`
  neu. Kein Image-Rebuild.
- **Frontend** (`apps/skip-web/src/**`, `static/**`) wird ebenfalls gesynct;
  Vite macht Hot Module Replacement.
- **Templates** (`templates/`) sind als Host-Volume gemountet – Änderungen sind
  sofort im Backend sichtbar.
- **Operator** (`apps/capability-operator/**`) wird nicht gesynct, weil Kopf
  Code nicht neu lädt; Skaffold baut das Image neu und deployt es.
- Änderungen an `Dockerfile`, `pyproject.toml`/`uv.lock` oder `package.json`
  lösen einen Image-Rebuild und Redeploy aus.
- Änderungen an Manifesten unter `deploy/` werden neu applied. CRDs und RGDs
  unter `deploy/crds/` sind bewusst nicht Teil von Skaffold (Ctrl-C würde sie
  samt aller Instanzen löschen) – dafür `make bootstrap` erneut ausführen.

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
kubectl logs -n platform-system deploy/capability-operator -f
kubectl logs -n kro deploy/kro -f
kubectl get resourcegraphdefinitions
kubectl get apptemplates -A
kubectl get claims -A
```

---

## 6. Tests, Linting, Formatierung

Python (aus dem Repo-Root, entspricht der CI in `.github/workflows/python-ci.yaml`):

```sh
make lint      # ruff check apps packages plugins
make test      # pytest über Apps, SDK und Capability-Plugins
make check     # beides
uv run --group dev ruff format apps
```

Die skip-api-Tests laden die echten Templates aus `templates/`; kein Test
braucht einen laufenden Cluster.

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
`template.yaml` (AppTemplate: Katalog-Metadaten, `parameters`, `capabilities`,
`components`) sowie optional `README.md`, `logo.svg` und `image/` (eigenes
Docker-Image). Das Backend übersetzt es beim Deploy in die generische
`Application`-RGD und in `CapabilityClaim`s; eine eigene RGD ist nicht nötig.
Das Modell ist in [`docs/architecture/template-model.md`](docs/architecture/template-model.md)
beschrieben.

Da `templates/` in den Cluster gemountet ist, braucht das Backend für neue
oder geänderte Templates keinen Neustart. Alle API-Endpunkte außer `/healthz`
erwarten ein Authentik-Bearer-Token (setzt die Web-UI nach dem Login); lokal
reicht alternativ der Header `X-User`:

```sh
# Katalog neu einlesen und anzeigen
curl -X POST -H 'X-User: dev@skip.de' http://api.localhost:8080/api/templates/reload
curl -H 'X-User: dev@skip.de' http://api.localhost:8080/api/templates
```

Ob ein Template korrekt geparst wird, prüft auch der Backend-Test
`uv run --group dev pytest apps/skip-api`, der die echten Templates lädt.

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
(`lsof -i :8080`) oder die Ports in `deploy/local/k3d-cluster.yaml` ändern – dann auch
`API_URL` in `apps/skip-web/.env` anpassen.

**Skaffold bricht mit Kustomize-Fehler ab.**
`make render` (= `kubectl kustomize deploy/local`) zeigt die genaue Ursache.
Häufig fehlt die `.env` (`make load-env`) oder ein in
`deploy/local/kustomization.yaml` referenziertes Verzeichnis ist leer.

**Backend-Pod startet nicht / CrashLoopBackOff.**
`kubectl logs -n platform-system deploy/platform-backend`. Typisch: Bootstrap
wurde nicht ausgeführt (CRDs fehlen) → `make bootstrap` nachholen.

**CapabilityClaim bleibt `ProvisioningFailed`.**
Meist ist LiteLLM nicht installiert (`MISTRAL_API_KEY` in `.env` leer, dann hat
`make install-litellm` übersprungen) oder noch nicht bereit (`kubectl get pods
-n litellm`). `kubectl logs -n platform-system deploy/capability-operator`
zeigt die Ursache; `forbidden` deutet auf fehlende RBAC in
`deploy/capability-operator/rbac.yaml`.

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
- [Plattform- vs. Infrastruktur-Repository](docs/architecture/repository-boundary.md)
- [Capability-Operator](apps/capability-operator/README.md)
- [Capability-Plugin LiteLLM](plugins/capabilities/litellm/README.md)
