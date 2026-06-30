# SKIP API

Die SKIP API ist der FastAPI-Backend-Teil der SKIP-Plattform. Sie lädt Template-Plugins, stellt deren Metadaten über eine HTTP-API bereit und bildet damit die Grundlage für spätere Funktionen wie Template-Details, Validierung und Deployments.

## Überblick

Die Komponente besteht aus folgenden Teilen:

- `main.py`: erstellt die FastAPI-Anwendung und definiert die HTTP-Endpunkte.
- `bootstrap.py`: baut den Template-Service zusammen und lädt die Templates beim Start.
- `templates/provider.py`: entdeckt Template-Plugins aus dem Plugin-Verzeichnis.
- `templates/repository.py`: speichert geladene Templates im Speicher.
- `templates/service.py`: fachliche Schicht zwischen Provider, Repository und API.
- `templates/definition.py`: beschreibt die Metadaten eines Templates.
- `templates/errors.py`: enthält die Fehlerklassen für Template-Fehler.

## Verwendete Tools und Bibliotheken

| Tool / Bibliothek | Zweck | Hinweis zur Installation |
|---|---|---|
| uv | Paketverwaltung und Ausführung | Wird im Projekt über den Workspace verwendet. Installation separat über Astral bzw. die offizielle uv-Dokumentation. |
| FastAPI | Webframework für die API | Wird über `uv sync` installiert. |
| Pydantic | Validierung und Antwortmodelle | Wird über `uv sync` installiert. |
| Uvicorn | ASGI-Server | Wird über `uv sync` installiert. |
| PyYAML | YAML-Verarbeitung | Wird über `uv sync` installiert. |
| skip-sdk | Gemeinsames SDK für Template-Entwicklung und Application Specs | Lokales Workspace-Paket. |

### Installation der Tools

Für die lokale Entwicklung werden die Abhängigkeiten mit uv installiert:

	uv sync --package skip-api

Falls uv lokal noch nicht vorhanden ist, muss es separat installiert werden. Im Docker-Image wird uv bereits eingebunden.

Die relevanten Projektabhängigkeiten sind in `pyproject.toml` definiert. Der Container nutzt das offizielle uv-Image im Dockerfile.

## Funktionsweise

Beim Start wird über `bootstrap.py` ein `TemplateService` erzeugt. Dieser kombiniert:

- einen `DirectoryTemplateProvider`, der Template-Pakete aus `/app/plugins/templates` lädt,
- ein `InMemoryTemplateRepository`, das die gefundenen Templates hält.

Der Provider durchsucht das Plugin-Verzeichnis rekursiv. Für jedes gefundene Paket wird das Modul importiert. Alle Klassen, die von `skip_sdk.Template` erben, werden als Template-Definition registriert.

Die API selbst stellt nur die Metadaten der geladenen Templates bereit. In `main.py` werden diese Daten auf ein kleines Antwortmodell reduziert, damit nach außen nur die relevanten Felder ausgegeben werden:

- id
- name
- version
- description

## HTTP-Endpunkte

| Methode | Endpunkt | Beschreibung |
|---|---|---|
| GET | `/healthz` | Gesundheitscheck der API |
| GET | `/api/templates` | Liste aller geladenen Templates |

### GET /healthz

Prüft, ob die API läuft.

Antwort:

	{"status": "ok"}

### GET /api/templates

Liefert alle geladenen Templates mit ihren Metadaten zurück.

## Lokaler Betrieb

Abhängigkeiten installieren:

	uv sync

API starten:

	uv run --package skip-api uvicorn main:app --app-dir apps/skip-api --reload

Die API ist dann unter `http://localhost:8000` erreichbar.

Anschließend muss das Cluster gestartet werden:
	bash scripts/run-local.sh

Befehle um das Cluster zu monitoren:
	Deployment löschen: kubectl delete deployment -n skip-local <app-name z.B. my-jupyter-app>
	Alle Pods anzeigen: kubectl get pods -A
	Logs eines Pods: kubectl logs -n skip-lokal <pod-name z.B. my-jupyter-app-2q431234>
	Cluster stoppen: k3d cluster delete skip-local

Applikation erstellen:
	Post /api/application/create/{template_id}:
		template_id: jupyter_template
		body: 
			{
  				"app_name": "my-jupyter-app",
  				"config": {
    				"app_name": "my-jupyter-app",
    				"cpu_cores": "1",
    				"memory_limit": "2Gi",
    				"extra_packages": ["numpy", "pandas", "matplotlib"]
  				}
			}
Applikation deployen:
	Post /api/application/deploy/{app_name}
		app_name: my-jupyter-app
		
Deployte App aufrufen:
	Netzwerkweiterleitung in "etc/hosts" eintragen: echo "127.0.0.1 my-jupyter-app.local" | sudo tee -a /etc/hosts
## Containerbetrieb

Der Container wird über das Dockerfile im Verzeichnis `apps/skip-api` gebaut. Dabei wird uv aus dem offiziellen Astral-Image übernommen und anschließend die API mit Uvicorn gestartet.

## Weitere Informationen

- API-Einstieg und Routen: `main.py`
- Service-Zusammenbau: `bootstrap.py`
- Template-Discovery: `templates/provider.py`
- Template-Repository: `templates/repository.py`
- Template-Definition: `templates/definition.py`
- Fehlerklassen: `templates/errors.py`
- Abhängigkeiten: `pyproject.toml`
- Container-Start: `Dockerfile`
- Gemeinsames Template-SDK: `packages/skip-sdk/README.md`

