# PG-SKIP-Platform: Deployment & Setup Guide

Diese Seite dokumentiert wie man PG-SKIP-Platform lokal und in Production einsetzt.

---

## Übersicht Deployment-Optionen

```mermaid
graph TB
    Dev["Development"]
    Local["Local (Docker Compose)"]
    K8S["Kubernetes (k3d)"]
    Prod["Production (Full K8s)"]
    
    Dev -->|Easy| Local
    Local -->|Testing| K8S
    K8S -->|Prod-like| Prod
    
    Dev -->|Advanced| K8S
    K8S -->|Deploy| Prod
    
    style Dev fill:#0ea5e9
    style Local fill:#06b6d4
    style K8S fill:#10b981
    style Prod fill:#f59e0b
```

---

## 1. Lokal - Ohne Docker

### Voraussetzungen

- Python 3.13+
- Node.js 22.18+
- uv (Python Package Manager)
- Git

### Installation

```bash
# 1. Repository klonen
git clone https://github.com/your-org/PG-SKIP-Platform.git
cd PG-SKIP-Platform

# 2. Python-Abhängigkeiten installieren
uv sync

# 3. Frontend-Abhängigkeiten installieren
cd apps/skip-web
npm install
cd ../..
```

### Backend starten

```bash
# Terminal 1: Backend API
uv run --package skip-api uvicorn main:app --app-dir apps/skip-api --reload

# API läuft auf: http://localhost:8000
# API Doku:     http://localhost:8000/docs
```

### Frontend starten

```bash
# Terminal 2: Frontend
cd apps/skip-web
npm run dev

# Frontend läuft auf: http://localhost:5173
```

### Zugriff

- **Frontend:** http://localhost:5173
- **Backend API:** http://localhost:8000
- **API Swagger UI:** http://localhost:8000/docs
- **API OpenAPI:** http://localhost:8000/openapi.json

---

## 2. Docker Compose (Empfohlen für Entwicklung)

Die schnellste Weg, alles zum Laufen zu bringen.

### Voraussetzungen

- Docker
- Docker Compose
- Git

### Start

```bash
# 1. Repository klonen
git clone https://github.com/your-org/PG-SKIP-Platform.git
cd PG-SKIP-Platform

# 2. Services starten (im Hintergrund)
docker compose up -d

# 3. Warten bis Container laufen
docker compose ps

# Output:
# NAME                COMMAND                  STATUS
# skip-api            "uv run --frozen ..."    Up 2 seconds
# skip-web            "npm run dev -- ..."     Up 2 seconds
```

### Logs anschauen

```bash
# Alle Logs
docker compose logs -f

# Nur API Logs
docker compose logs -f skip-api

# Nur Web Logs
docker compose logs -f skip-web
```

### Services verwalten

```bash
# Stop all services
docker compose down

# Stop & remove volumes
docker compose down -v

# Rebuild images
docker compose build

# Rebuild & restart
docker compose up --build -d
```

### Zugriff

- **Frontend:** http://localhost:5173
- **Backend API:** http://localhost:8000
- **API Docs:** http://localhost:8000/docs

---

## 3. Kubernetes - Lokale Entwicklung (k3d)

Für ein produktionsähnliches Environment lokal.

### Voraussetzungen

- Docker
- k3d
- kubectl
- Skaffold
- Git

### Installation

```bash
# macOS
brew install k3d kubectl skaffold

# Linux
# (siehe offizielle Docs)

# Verify
k3d version
kubectl version
skaffold version
```

### Cluster Setup

```bash
# 1. Automatisches Setup mit Script
cd PG-SKIP-Platform
./scripts/run-local.sh --recreate

# Dieser Script:
# - Erstellt k3d Cluster
# - Erstellt Container Registry
# - Konfiguriert kubectl
# - Erstellt Namespace

# Output:
# Cluster k3d-skip-local created
# Registry k3d-skip-registry created
# ...
```

### Skaffold Dev Mode (Hot Reload)

```bash
# Terminal: Skaffold mit Auto-Reload
skaffold dev --default-repo localhost:5001

# Skaffold wird:
# - Images bauen
# - In Registry pushen
# - Im Cluster deployen
# - Logs streamen
# - Bei Codeänderungen neu deployen
```

### Oder: Mit Script

```bash
# Script mit Skaffold Dev
./scripts/run-local.sh --dev

# Das entspricht:
# 1. Cluster setup
# 2. skaffold dev starten
```

### Manuelles Deployment

```bash
# 1. Image bauen & in Registry pushen
docker build -f apps/skip-api/Dockerfile -t localhost:5001/skip-api:latest .
docker push localhost:5001/skip-api:latest

# 2. Mit Kustomize deployen
kubectl apply -k k8s/overlays/local

# 3. Services prüfen
kubectl get pods -n skip-local
kubectl get svc -n skip-local

# 4. Port Forwarding
kubectl port-forward -n skip-local svc/skip-api 8000:8000
kubectl port-forward -n skip-local svc/skip-web 5173:5173
```

### Zugriff

```bash
# Nach ./scripts/run-local.sh läuft alles auf:
# http://localhost:8000  (API)
# http://localhost:5173  (Web)

# Oder mit Port Forwarding:
kubectl port-forward svc/skip-api 8000:8000 &
kubectl port-forward svc/skip-web 5173:5173 &
```

### Cluster cleanup

```bash
# Delete cluster
k3d cluster delete skip-local

# Delete registry
k3d registry delete skip-registry

# Oder mit Script
./scripts/run-local.sh --recreate
```

---

## 4. Docker Image Details

### API Image

```dockerfile
# apps/skip-api/Dockerfile

FROM python:3.13-slim

# Environment
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV UV_LINK_MODE=copy

# Install uv
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

WORKDIR /app

# Copy Projektdateien
COPY . .

# Install dependencies
RUN uv sync --frozen --package skip-api

EXPOSE 8000

# Start API
CMD ["uv", "run", "--frozen", "--package", "skip-api", "uvicorn", "main:app", "--app-dir", "apps/skip-api", "--host", "0.0.0.0", "--port", "8000"]
```

**Charakteristiken:**
- `--frozen`: Nur vordefinierte Dependencies (uv.lock)
- `--package skip-api`: Nur skip-api installieren (nicht ganze Workspace)
- `--host 0.0.0.0`: Lauscht auf allen Interfaces (wichtig für Container)

### Web Image

```dockerfile
# apps/skip-web/Dockerfile

FROM node:22.18-slim

WORKDIR /app
COPY ./package*.json .

RUN npm i

COPY . .

EXPOSE 5173

CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]
```

### Image bauen

```bash
# API
docker build -f apps/skip-api/Dockerfile -t skip-api:latest .

# Web
docker build -f apps/skip-web/Dockerfile -t skip-web:latest .

# Mit Docker Compose
docker compose build

# Inspect Image
docker image inspect skip-api:latest
docker image ls
```

---

## 5. Docker Compose File Details

```yaml
# docker-compose.yaml

services:
  skip-api:
    container_name: skip-api
    build:
      context: .
      dockerfile: ./apps/skip-api/Dockerfile
    ports:
      - '8000:8000'
    volumes:
      - .:/app
      - /app/.venv
    command: 'uv run --frozen --package skip-api uvicorn main:app --app-dir apps/skip-api --host 0.0.0.0 --port 8000 --reload'
    environment:
      - DEBUG=true

  skip-web:
    container_name: skip-web
    build:
      context: ./apps/skip-web
    ports:
      - '5173:5173'
    volumes:
      - ./apps/skip-web:/app
      - ./plugins/templates:/app/plugins/templates
      - /app/node_modules
    environment:
      - API_URL=http://skip-api:8000
      - VITE_API_URL=http://localhost:8000
    command: npm run dev -- --host 0.0.0.0
    depends_on:
      - skip-api
```

**Erklärung:**

- `build.context`: Dockerfile Kontext
- `ports`: Host:Container Port Mapping
- `volumes`: Code Sync & Dependencies
- `environment`: Umgebungsvariablen
- `depends_on`: Container-Abhängigkeiten
- `--reload`: Automatischer Reload bei Code-Änderungen (nur Dev!)

---

## 6. Kubernetes Deployment

### Kustomize Struktur

```
k8s/
├── base/
│   ├── deployment.yaml
│   ├── service.yaml
│   ├── kustomization.yaml
│   └── configmap.yaml
│
└── overlays/
    └── local/
        ├── kustomization.yaml
        └── patches/
            └── env.yaml
```

### Base Deployment

```yaml
# k8s/base/deployment.yaml

apiVersion: apps/v1
kind: Deployment
metadata:
  name: skip-api
spec:
  replicas: 1
  selector:
    matchLabels:
      app: skip-api
  template:
    metadata:
      labels:
        app: skip-api
    spec:
      containers:
      - name: skip-api
        image: skip-api:latest
        imagePullPolicy: Never  # Local k3d development
        ports:
        - containerPort: 8000
        env:
        - name: DEBUG
          value: "true"
        resources:
          requests:
            cpu: 500m
            memory: 512Mi
          limits:
            cpu: 1000m
            memory: 1Gi
```

### Service

```yaml
# k8s/base/service.yaml

apiVersion: v1
kind: Service
metadata:
  name: skip-api
spec:
  selector:
    app: skip-api
  ports:
  - protocol: TCP
    port: 8000
    targetPort: 8000
  type: LoadBalancer
```

### Kustomize Config

```yaml
# k8s/base/kustomization.yaml

apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization

namespace: skip-local

resources:
- deployment.yaml
- service.yaml

commonLabels:
  app.kubernetes.io/name: skip-platform
```

### Deploy

```bash
# Apply base config
kubectl apply -k k8s/base

# Apply local overlay
kubectl apply -k k8s/overlays/local

# Check status
kubectl get pods -n skip-local
kubectl get svc -n skip-local

# View logs
kubectl logs -n skip-local deployment/skip-api -f
```

---

## 7. Umgebungsvariablen

### Backend (.env oder docker-compose)

| Variable | Standard | Beschreibung |
|----------|----------|-------------|
| `DEBUG` | `false` | Debug Mode |
| `LOG_LEVEL` | `INFO` | Logging Level |
| `TEMPLATES_DIR` | `plugins/templates` | Plugin Directory |

### Frontend (npm env oder .env.local)

| Variable | Standard | Beschreibung |
|----------|----------|-------------|
| `VITE_API_URL` | `http://localhost:8000` | Backend API URL |
| `API_URL` | `http://skip-api:8000` | (Docker Compose) Backend URL |

### Docker Compose Environment

```yaml
environment:
  - VITE_API_URL=http://localhost:8000  # Frontend Client-Sicht
  - API_URL=http://skip-api:8000        # Container Netzwerk
```

---

## 8. Production Deployment

### Considerations

- **Image Registry**: Private Registry (ECR, Harbor, etc.)
- **Database**: PostgreSQL oder MongoDB für Persistierung
- **Secrets Management**: Kubernetes Secrets oder Vault
- **Scaling**: Multiple Replicas, Load Balancer
- **Monitoring**: Prometheus, Grafana
- **Logging**: ELK Stack oder Cloud Logging
- **Networking**: Ingress Controller, TLS/SSL
- **Security**: Network Policies, RBAC, Pod Security Policies

### Beispiel Production Deployment

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: skip-api
  namespace: skip-prod
spec:
  replicas: 3              # 3 pods
  strategy:
    type: RollingUpdate
    rollingUpdate:
      maxSurge: 1
      maxUnavailable: 0
  selector:
    matchLabels:
      app: skip-api
  template:
    metadata:
      labels:
        app: skip-api
    spec:
      serviceAccountName: skip-api
      securityContext:
        runAsNonRoot: true
        runAsUser: 1000
      containers:
      - name: skip-api
        image: registry.example.com/skip-api:1.0.0
        imagePullPolicy: Always
        imagePullSecrets:
        - name: registry-secret
        ports:
        - name: http
          containerPort: 8000
        env:
        - name: DEBUG
          value: "false"
        - name: LOG_LEVEL
          value: "WARNING"
        - name: DATABASE_URL
          valueFrom:
            secretKeyRef:
              name: db-credentials
              key: url
        livenessProbe:
          httpGet:
            path: /healthz
            port: 8000
          initialDelaySeconds: 10
          periodSeconds: 10
        readinessProbe:
          httpGet:
            path: /healthz
            port: 8000
          initialDelaySeconds: 5
          periodSeconds: 5
        resources:
          requests:
            cpu: 500m
            memory: 512Mi
          limits:
            cpu: 1000m
            memory: 1Gi
---
apiVersion: v1
kind: Service
metadata:
  name: skip-api
  namespace: skip-prod
spec:
  type: LoadBalancer
  selector:
    app: skip-api
  ports:
  - protocol: TCP
    port: 80
    targetPort: 8000
---
apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
metadata:
  name: skip-api-hpa
  namespace: skip-prod
spec:
  scaleTargetRef:
    apiVersion: apps/v1
    kind: Deployment
    name: skip-api
  minReplicas: 3
  maxReplicas: 10
  metrics:
  - type: Resource
    resource:
      name: cpu
      target:
        type: Utilization
        averageUtilization: 70
  - type: Resource
    resource:
      name: memory
      target:
        type: Utilization
        averageUtilization: 80
```

---

## 9. Troubleshooting

### Problem: Container starten nicht

```bash
# Logs anschauen
docker compose logs skip-api
docker compose logs skip-web

# Einzelnen Container starten
docker compose run --rm skip-api bash

# Image inspizieren
docker image inspect skip-api:latest
```

### Problem: Port wird bereits verwendet

```bash
# Anderer Port in docker-compose.yaml
ports:
  - '8001:8000'  # Statt 8000:8000

# Oder: Existierende Process finden
lsof -i :8000
kill -9 <PID>
```

### Problem: API nicht erreichbar von Frontend

```bash
# In docker-compose.yaml:
environment:
  - API_URL=http://skip-api:8000  # Container sehen sich
  - VITE_API_URL=http://localhost:8000  # Browser sieht Host

# Überprüfe Container Netzwerk
docker network ls
docker network inspect skip-platform_default
```

### Problem: k3d Cluster nicht startbar

```bash
# Cluster Status
k3d cluster ls

# Cluster Logs
k3d cluster logs skip-local

# Cluster neustart
k3d cluster stop skip-local
k3d cluster start skip-local

# Full Rebuild
k3d cluster delete skip-local
./scripts/run-local.sh --recreate
```

---

## 10. Performance Optimization

### Docker Compose

```yaml
services:
  skip-api:
    # Multi-stage build (Dockerfile)
    # CPU/Memory Limits
    mem_limit: 1g
    cpus: 1.0
    
    # Only reload on specific files
    volumes:
      - ./apps/skip-api:/app
      - /app/.venv  # Exclude venv
```

### Kubernetes

```yaml
resources:
  requests:      # Minimum guaranteed
    cpu: 500m
    memory: 512Mi
  limits:        # Maximum allowed
    cpu: 1000m
    memory: 1Gi
```

---

## Checkliste: Local Development Setup

- [ ] Python 3.13+ installiert
- [ ] Node.js 22.18+ installiert
- [ ] uv installiert
- [ ] Repository geklont
- [ ] `uv sync` erfolgreich
- [ ] `npm install` erfolgreich (skip-web)
- [ ] Backend startet auf http://localhost:8000
- [ ] Frontend startet auf http://localhost:5173
- [ ] API Endpoint `/healthz` antwortet
- [ ] Templates werden vom API geladen

---

**Siehe auch:**
- [Backend API](03_Backend_API.md)
- [Frontend Web](04_Frontend_Web.md)
- [Entwicklung](07_Entwicklung.md)

**Letzte Aktualisierung:** 2026-06-15
