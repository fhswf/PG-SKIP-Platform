# PG-SKIP-Platform

Skip Core ist eine Webanwendung zur Verwaltung und Bereitstellung von Kubernetes-Templates. Das System ermöglicht das einfache Deployen von vordefinierten Templates mit konfigurierbaren Parametern.

## Projektstruktur

```
skip-core/
├── skip-backend/         # FastAPI Backend (Python)
├── skip-frontend/        # SvelteKit Frontend (TypeScript)
├── skip-template-sdk/    # SDK für Template-Entwicklung
├── docker-compose.yaml   # Docker Compose Konfiguration
└── docs/                 # Dokumentation
```

## Voraussetzungen

- Docker
- Docker Compose

## Schnellstart mit Docker

### 1. Projekt klonen

```bash
cd skip-core
```

### 2. Container starten

```bash
# Alle Services starten (Backend + Frontend)
docker compose up -d
```

### 3. Services zugreifen

- **Frontend:** http://localhost:5173
- **Backend API:** http://localhost:3000

### 4. Container stoppen

```bash
# Alle Container herunterfahren
docker compose down
```

## Entwicklung

### Backend einzeln starten

```bash
# In das Backend-Verzeichnis wechseln
cd skip-backend

# Mit uv (empfohlen)
uv run uvicorn main:app --reload

# Oder mit pip
pip install -r requirements.txt
python -m uvicorn main:app --reload
```

Das Backend läuft auf http://localhost:8000

### Frontend einzeln starten

```bash
# In das Frontend-Verzeichnis wechseln
cd skip-frontend

# Abhängigkeiten installieren
npm install

# Entwicklungsserver starten
npm run dev
```

Das Frontend läuft auf http://localhost:5173

## API Endpunkte

| Methode | Endpunkt | Beschreibung |
|---------|----------|--------------|
| GET | `/api/templates` | Liste aller verfügbaren Templates |
| GET | `/api/templates/{id}` | Details zu einem spezifischen Template |
| POST | `/api/deploy` | Template deployen |
| GET | `/api/deployments` | Liste aller Deployments |
| GET | `/api/deployments/{id}` | Status eines Deployments |

## Docker Compose Details

| Service | Container Name | Port (Host:Container) | Beschreibung |
|---------|---------------|----------------------|--------------|
| skip-backend | skip-backend | 3000:8000 | FastAPI Backend |
| skip-frontend | skip-frontend | 5173:5173 | SvelteKit Frontend |

## Umgebungsvariablen

### Backend

| Variable | Standardwert | Beschreibung |
|----------|--------------|--------------|
| `DRY_RUN` | `False` | Simuliert Deployments ohne tatsächliche Kubernetes-Operationen |

### Frontend

| Variable | Standardwert | Beschreibung |
|----------|--------------|--------------|
| `API_URL` | `http://skip-backend:8000` | URL des Backend-Services (wird in Docker automatisch gesetzt) |


# Plugin Erstellen

Im Verzeichnis `./plugins/templates` ein neues package mit `uv` erstellen:

```bash
uv init --lib <template-name>
```

Danach in das Verzeichnis des neuen Templates wechseln und mit `uv add skip-sdk` das SDK als Abhängigkeit installieren.

Anschließend nochmal `uv sync --all-packages` ausführen.
