# Schnellstart: SKIP Plattform testen

Diese Anleitung führt dich Schritt für Schritt durch das lokale Setup und das Starten der **SKIP Plattform**. Am Ende hast du einen lokalen Kubernetes-Cluster laufen, auf dem das Frontend, das Backend, Hilfsdienste und Templates bereitgestellt sind.

---

## 📋 Voraussetzungen

Stelle sicher, dass folgende Software auf deinem Entwickler-System installiert ist:

| Werkzeug | Zweck |
| :--- | :--- |
| **Docker** | Container-Laufzeitumgebung |
| **just** | Task Runner für Plattform-Befehle |
| **k3d** | Lokaler Kubernetes-in-Docker Cluster |
| **kubectl** | Kubernetes CLI |
| **helm** | Paketmanager (für KRO-Installation) |
| **skaffold** | Continuous Development & Build Tool |
| **uv** | Moderner Python Paket- und Projektmanager |
| **Node.js / npm** | Für das SvelteKit-Frontend (optional bei reinem Container-Betrieb) |

!!! tip "Hinweis"
    Unter Linux (z.B. Ubuntu/Debian) können `just`, `k3d`, `skaffold` und `uv` schnell über deren offizielle Paketquellen oder GitHub-Releases bezogen werden.

---

## 🚀 1. Cluster erstellen und Plattform initialisieren

Führe im Wurzelverzeichnis des Repositories folgenden Befehl aus:

```bash
just create-local
```

### Was passiert im Hintergrund?

1. **`_create-cluster`**: Erstellt einen lokalen **k3d-Cluster** namens `skip-local` mit 1 Server, 1 Agent und Port-Forwardings (`8080:80`, `8443:443`).
2. **`setup`**:
   - **`bootstrap`**: Installiert **KRO (Kube Resource Orchestrator)** via Helm, wendet RBAC-Rollen an und registriert die `AppTemplate` CustomResourceDefinition (`apptemplates.platform.skip.de`).
   - **`deploy-local`**: Erstellt bei Bedarf eine lokale `.env`-Datei und deployt via **Skaffold** alle Basiskomponenten (`skip-api`, `skip-web`, `litellm`, `minio`).
   - **`templates`**: Registriert alle ResourceGraphDefinitions (`rgd.yaml`) und Katalog-Einträge (`catalog.yaml`) aus dem `templates/`-Verzeichnis (z.B. `jupyternotebook`, `marimo`).

---

## 💻 2. Entwicklungsumgebung starten (Live-Reload)

Um aktiv an der Plattform zu arbeiten oder Live-Port-Forwards zu aktivieren:

```bash
just dev-local
```

Skaffold überwacht nun deine Code-Änderungen in `apps/skip-api` und `apps/skip-web`, baut Container-Images bei Bedarf automatisch neu und hält folgende Port-Weiterleitungen offen:

| Dienst | Port | URL | Beschreibung |
| :--- | :--- | :--- | :--- |
| **skip-web** | `5173` | [http://localhost:5173](http://localhost:5173) | Frontend Web-Oberfläche |
| **skip-api** | `8000` | [http://localhost:8000](http://localhost:8000) | FastAPI Control Plane Backend |
| **skip-api Docs** | `8000` | [http://localhost:8000/docs](http://localhost:8000/docs) | Interaktive Swagger / OpenAPI Doku |
| **Authentik** | `9002` | [http://auth.localhost:8080](http://auth.localhost:8080) | Identity Provider & SSO (Port-Forward: `localhost:9002`) |
| **MinIO API** | `9000` | [http://localhost:9000](http://localhost:9000) | S3-kompatible Object Storage API |
| **MinIO Console** | `9001` | [http://localhost:9001](http://localhost:9001) | Web-Interface für MinIO Speicher |

!!! note "Ingress-Routing"
    Über den k3d Traefik Ingress LoadBalancer sind die Dienste unter ihren Subdomains auf Port `8080` erreichbar:  
    - Web-UI: `http://localhost:8080`  
    - Backend-API: `http://api.localhost:8080`  
    - Authentik: `http://auth.localhost:8080`  
    Ausführliche Details findest du im [Ingress & Routing Leitfaden](../deployment/ingress.md).

---

## 🧪 3. Plattform testen

### A. Template über die Web-UI starten

1. Öffne im Browser [http://localhost:5173](http://localhost:5173).
2. Du siehst den **Template-Katalog** mit verfügbaren Templates wie *Jupyter Notebook* oder *Marimo*.
3. Klicke auf ein Template (z.B. **Jupyter Notebook**).
4. Das Formular wird dynamisch generiert (z.B. Auswahl der Variante `minimal`, `scipy`, `datascience` und Speichergröße `1Gi`).
5. Gib deiner Instanz einen Namen (z.B. `my-jupyter-test`) und wähle den Namespace (z.B. `team-data`).
6. Klicke auf **Deploy**.
7. Die Instanz wechselt in den Status `Deploying` und nach erfolgreichem Start auf `Running`.

### B. Template über die API starten (cURL / HTTP)

Du kannst dieselbe Operation auch direkt über die REST-API ausführen:

```bash
# 1. Verfügbare Templates abfragen
curl -s http://localhost:8000/api/templates -H "x-user: demo-user" | jq .

# 2. Schema für Jupyter Notebook abfragen
curl -s http://localhost:8000/api/templates/jupyternotebook/schema -H "x-user: demo-user" | jq .

# 3. Neue Jupyter-Instanz erzeugen
curl -X POST http://localhost:8000/api/apps \
  -H "Content-Type: application/json" \
  -H "x-user: demo-user" \
  -d '{
    "template": "jupyternotebook",
    "name": "my-notebook",
    "namespace": "team-data",
    "values": {
      "variant": "minimal",
      "storageSize": "1Gi"
    }
  }'

# 4. Eigene laufende Apps abfragen
curl -s http://localhost:8000/api/apps -H "x-user: demo-user" | jq .
```

---

## 🔍 4. Status und Cluster prüfen

Um den Status aller Platform-Komponenten auf einen Blick zu sehen:

```bash
just status
```

Oder direkt mit `kubectl`:

```bash
# KRO Pods anzeigen
kubectl get pods -n kro

# System-Pods anzeigen
kubectl get pods -n platform-system

# Eigene App-Pods anzeigen (z.B. im Namespace team-data)
kubectl get pods -n team-data

# KRO Resource Graphs und AppTemplates anzeigen
kubectl get rgd
kubectl get apptemplates
```

---

## 🧹 5. Cluster stoppen oder zurücksetzen

| Aktion | Befehl | Beschreibung |
| :--- | :--- | :--- |
| **Cluster pausieren** | `just stop-local` | Hält die Docker-Container des k3d-Clusters an |
| **Cluster fortsetzen** | `just start-local` | Startet den pausierten k3d-Cluster wieder |
| **Cluster löschen** | `just delete-local` | Löscht den lokalen k3d-Cluster rückstandslos |
| **Cluster komplett neu aufsetzen** | `just reset-local` *(oder `just nuke`)* | Löscht den Cluster und richtet ihn frisch von 0 auf ein |
