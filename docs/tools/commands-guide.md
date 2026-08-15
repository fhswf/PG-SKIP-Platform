# Entwickler-Befehle & Cheatsheet

Diese Seite bietet eine praxisorientierte Anleitung und Befehlsreferenz für die wichtigsten Entwickler-Tools im Projekt: **`just`**, **`kubectl`**, **`uv`** und **`kro`** (sowie ergänzend **`k3d`** und **`skaffold`**).

---

## 1. ⚡ `just` – Der zentrale Task-Runner

[`just`](https://github.com/casey/just) ist der Standard-Einstiegspunkt für alle Automatisierungs- und Entwicklungs-Tasks im Repository.

```mermaid
graph LR
    just["just <command>"] --> Cluster["k3d / Cluster"]
    just --> Deploy["Skaffold / Kustomize"]
    just --> Templates["KRO Templates"]
    just --> Docs["MkDocs"]
```

### 📋 Wichtigste Befehle

| Befehl | Zweck | Wann nutzen? |
| :--- | :--- | :--- |
| `just` *(oder `just --list`)* | Zeigt alle im `justfile` definierten Befehle an | Zur schnellen Orientierung |
| `just create-local` | Erstellt den k3d-Cluster, installiert KRO und deployt Plattform & Templates | Einmalig beim Start oder nach dem Löschen |
| `just dev-local` | Startet Skaffold mit Live-Code-Reload und Port-Forwards (`5173`, `8000`, `9000`, `9001`) | Während der aktiven Entwicklung |
| `just templates` | Wendet alle `rgd.yaml` und `catalog.yaml` aus `templates/` neu an | Nach dem Erstellen/Ändern von Templates |
| `just status` | Zeigt KRO Pods, RGDs und AppTemplates auf einen Blick | Zur schnellen Funktionsprüfung |
| `just stop-local` | Pausiert den k3d-Cluster (spart Akku & RAM) | Am Feierabend |
| `just start-local` | Setzt den pausierten k3d-Cluster fort | Am nächsten Tag |
| `just reset-local` *(oder `just nuke`)* | Löscht den Cluster restlos und setzt ihn von Grund auf neu auf | Bei inkonsistentem/kaputtem Clusterzustand |
| `just docs-start` | Startet den MkDocs-Server unter `http://localhost:8001/PG-SKIP-Platform/` | Zur Vorschau der Dokumentation |
| `just docs-stop` | Beendet den MkDocs-Server | Nach der Doku-Arbeit |

---

## 2. ☸️ `kubectl` – Kubernetes Cluster-Management

[`kubectl`](https://kubernetes.io/docs/reference/kubectl/) steuert und inspiziert die Ressourcen auf dem Kubernetes-Cluster.

### 🔍 Cluster- und Pod-Status untersuchen

```bash
# Alle Pods in allen relevanten Namespaces anzeigen
kubectl get pods -A

# Pods im Plattform-System anzeigen (skip-api, skip-web, minio, litellm)
kubectl get pods -n platform-system

# Pods im KRO-Controller Namespace anzeigen
kubectl get pods -n kro

# User-Pods im Tenant-Namespace anzeigen (z.B. laufende Jupyter/Marimo Instanzen)
kubectl get pods -n team-data
```

### 🪵 Logs und Debugging

```bash
# Live-Logs des FastAPI-Backends verfolgen
kubectl logs -n platform-system -l app.kubernetes.io/name=skip-api -f

# Live-Logs des Frontends verfolgen
kubectl logs -n platform-system -l app.kubernetes.io/name=skip-web -f

# Live-Logs des KRO Controllers verfolgen
kubectl logs -n kro -l app.kubernetes.io/name=kro -f

# Detaillierte Fehlerbeschreibung eines Pods / Events auslesen
kubectl describe pod <pod-name> -n <namespace>

# Interaktive Shell in einem laufenden Container öffnen
kubectl exec -it <pod-name> -n <namespace> -- /bin/sh
```

### 🔌 Port-Forwarding (manueller Notfallzugriff)

Falls Skaffold nicht läuft, kannst du Ports direkt mit `kubectl` weiterleiten:

```bash
# Backend auf localhost:8000 tunneln
kubectl port-forward -n platform-system svc/platform-backend 8000:80

# Frontend auf localhost:5173 tunneln
kubectl port-forward -n platform-system svc/skip-web 5173:5173

# MinIO Console auf localhost:9001 tunneln
kubectl port-forward -n platform-system svc/minio 9001:9001
```

---

## 3. 🐍 `uv` – Python Paket- & Workspace-Manager

[`uv`](https://github.com/astral-sh/uv) ist ein extrem schneller Python-Paketmanager. Er verwaltet das Workspace-Setup für das Backend (`skip-api`) und die Dokumentation (`mkdocs`).

### 📦 Workspace- & Abhängigkeitsverwaltung

```bash
# Alle Abhängigkeiten des Workspace installieren / synchronisieren
uv sync

# Abhängigkeiten inklusive Dokumentations-Tools (mkdocs-material etc.) synchronisieren
uv sync --group docs

# Nur Abhängigkeiten für skip-api synchronisieren
uv sync --package skip-api

# Neues Paket zu skip-api hinzufügen
uv add fastapi --package skip-api

# Lockfile aktualisieren
uv lock
```

### 🚀 Ausführen von Skripten und Tools

Mit `uv run` führst du Befehle in der isolierten virtuellen Umgebung aus, ohne das `venv` manuell mit `source .venv/bin/activate` aktivieren zu müssen:

```bash
# Backend lokal außerhalb von Docker starten
cd apps/skip-api
uv run uvicorn main:app --reload --port 8000

# Dokumentation manuell bauen
uv run --group docs mkdocs build

# Dokumentationsserver lokal starten (auf Port 8001)
uv run --group docs mkdocs serve -a 127.0.0.1:8001
```

---

## 4. 🧮 `kro` – Kube Resource Orchestrator

[KRO](https://kro.run/) orchestriert Multi-Ressourcen-Graphen. In SKIP werden damit Templates wie Jupyter Notebooks in echte Kubernetes-Ressourcen übersetzt.

```mermaid
graph TD
    RGD["ResourceGraphDefinition<br/>(rgd.yaml)"] -->|kro controller| CRD["CustomResourceDefinition<br/>(z.B. jupyternotebooks.kro.run)"]
    CRD -->|User / API erzeugt| CR["Custom Resource Instanz<br/>(my-notebook)"]
    CR -->|kro reconciler| K8sObjects["PVC + Deployment + Service"]
```

### 📋 KRO-Ressourcen inspizieren

```bash
# Alle registrierten ResourceGraphDefinitions anzeigen
kubectl get resourcegraphdefinitions
# Kurzform:
kubectl get rgd

# Details einer RGD inspizieren (Schema, Resources, Status)
kubectl describe rgd jupyternotebook

# Plattform-Katalog-Einträge anzeigen
kubectl get apptemplates
kubectl describe apptemplate jupyternotebook
```

### 🧪 KRO-Instanzen (Deployments) prüfen

Wenn ein Benutzer ein Notebook (z.B. `my-notebook`) über die Web-UI gestartet hat:

```bash
# Alle Instanzen des KRO-Kinds 'JupyterNotebook' im Namespace anzeigen
kubectl get jupyternotebooks.kro.run -n team-data

# Detaillierten KRO-Zustand und Statusbedingungen abfragen
kubectl describe jupyternotebooks.kro.run my-notebook -n team-data

# Vom KRO Controller automatisch erzeugte Unter-Ressourcen ansehen
kubectl get pvc,deployment,pods -n team-data -l app=my-notebook
```

### 🛠️ KRO-Templates manuell testen & anwenden

```bash
# 1. RGD anwenden
kubectl apply -f templates/jupyternotebook/rgd.yaml

# 2. Warten bis KRO die CRD etabliert hat
kubectl wait --for=condition=Ready resourcegraphdefinition/jupyternotebook --timeout=60s

# 3. AppTemplate Katalog-Eintrag anwenden
kubectl apply -f templates/jupyternotebook/catalog.yaml
```

---

## 5. 🚢 `k3d` & `skaffold` Cheatsheet

### `k3d` (Cluster-Ebene)
```bash
# Cluster-Liste anzeigen
k3d cluster list

# Container-Images manuell in den k3d-Cluster laden (ohne Registry-Push)
k3d image import <image-name>:latest -c skip-local

# Kubeconfig des k3d Clusters neu in die lokale ~/.kube/config einbinden
k3d kubeconfig merge skip-local --set-current
```

### `skaffold` (Dev & Pipeline)
```bash
# Plattform einmalig bauen und deployen
skaffold run

# Plattform mit Live-Reload und automatischer Log-Ausgabe starten
skaffold dev

# Alle von Skaffold deployten Plattform-Ressourcen löschen
skaffold delete
```

---

## 💡 Typischer Entwickler-Workflow im Alltag

```bash
# 1. Lokale Arbeitsumgebung starten
just dev-local

# 2. In einem zweiten Terminal: Status oder Logs prüfen
just status
kubectl get pods -n platform-system

# 3. Neues Template hinzugefügt?
just templates

# 4. Feierabend
STRG+C (beendet just dev-local)
just stop-local
```
