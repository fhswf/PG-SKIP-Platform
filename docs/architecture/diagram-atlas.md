# Architekturdiagramme

Die Diagramme führen vom Überblick zu den Abläufen einzelner Funktionen.
Beschriftungen sind auf Englisch, damit die Bilder auch separat verwendbar sind.
SVG eignet sich zum Zoomen, PNG zum Einfügen in Präsentationen.

## 1. Systemkontext

Benutzer verwenden SKIP zum Bereitstellen von Anwendungen und zum Verwalten
von Dateien und Teams. Authentik, Objektspeicher und LiteLLM liefern gemeinsame Dienste.

![Systemkontext](diagrams/01-context.svg)

[PNG herunterladen](diagrams/01-context.png)

## 2. Laufzeitkomponenten

Die API liest Templates aus Dateien oder Git-Snapshots. Sie verwaltet Application-
und CapabilityClaim-Ressourcen über die Kubernetes-API. KRO und der Capability-Operator
übernehmen die asynchrone Verarbeitung. Gestrichelte violette Kanten zeigen Steuerung,
Reconciliation und die Bereitstellung von Credentials; durchgezogene Kanten zeigen
Anfragen, Datenzugriff und Abhängigkeiten.

![Laufzeitkomponenten](diagrams/02-runtime.svg)

[PNG herunterladen](diagrams/02-runtime.png)

Die Gruppierung ist logisch: konkrete Namespaces und die Platzierung externer
Dienste hängen von der Umgebung ab. Die lokalen Shared-Service-Manifeste unter
`deploy/infra/` verwenden eigene Namespaces, beispielsweise `authentik`, `litellm`
und `silo`. PostgreSQL hält die Daten von Authentik und LiteLLM; App-Zustand liegt
in Kubernetes, Dateien und Freigabemetadaten liegen im Objektspeicher.

## 3. Deployment einer Anwendung

Ein AppTemplate ist eine Datei, keine Kubernetes-CRD. Jede Komponente wird zu
einer generischen Application-Instanz; Capabilities werden als Claims angefordert.
Vor dem Anlegen prüft die API alle Application-Instanzen per Dry-Run. Bei einem
Fehler während des Anlegens entfernt sie bereits erzeugte Instanzen wieder.
Der Ablauf ist eine Abhängigkeitsansicht, kein zeitlich maßstabsgetreues Sequenzdiagramm.

![Deployment](diagrams/03-deployment.svg)

[PNG herunterladen](diagrams/03-deployment.png)

Services, Ingress und PVC entstehen nach Bedarf. `GET /api/apps` gruppiert die
Komponenten und aggregiert ihren Status zu `Deploying`, `Running` oder `Failed`.

## 4. LLM-Capability

Der Operator lädt Plugins über die Entry-Point-Gruppe `skip.capabilities`.
Das `llm-access`-Plugin provisioniert einen virtuellen LiteLLM-Key pro Claim und
schreibt Endpunkt und Key in ein Secret im App-Namespace. Beim Löschen des Claims
widerruft das Plugin den Key; temporäre Fehler führen zu Wiederholungen.

![Capability-Lifecycle](diagrams/04-capabilities.svg)

[PNG herunterladen](diagrams/04-capabilities.png)

Claims referenzieren alle Komponenten-Instanzen als Owner. Erst nach dem Löschen
der letzten Instanz entfernt Kubernetes den Claim; das Secret ist dem Claim zugeordnet.

## 5. Dateizugriff und Freigaben

Die API prüft Home-Präfixe und Freigaben für Benutzer beziehungsweise Gruppen.
Sie stellt zeitlich begrenzte URLs aus. Datei-Uploads und -Downloads laufen
anschließend direkt zwischen Browser und S3-Endpunkt. Freigaberegeln liegen als
JSON-Objekte unter `_shares/`, Benutzerdateien unter `home/<username>/`.

![Dateizugriff](diagrams/05-storage.svg)

[PNG herunterladen](diagrams/05-storage.png)

## Reproduzieren und aktualisieren

Voraussetzungen: Python ab 3.10, `uv` und Graphviz (`dot` im PATH).
Im Repository-Verzeichnis ausführen:

```sh
uv run docs/architecture/diagrams/platform_diagrams.py
```

Die Python-Datei deklariert `diagrams==0.24.4` als Script-Abhängigkeit; `uv` richtet
dafür eine isolierte Umgebung ein. Es werden alle fünf Diagramme als SVG und PNG
neben dem Script erzeugt. Die Bibliothek unterstützt diese Ausgabeformate direkt
([Diagrams-Dokumentation](https://diagrams.mingrammer.com/docs/guides/diagram)).

Quellen für das dargestellte Modell: `services/skip-api/src/skip_api/deploy/`,
`services/skip-api/src/skip_api/templates/`, `services/skip-api/src/skip_api/storage/service.py`,
`services/capability-operator/main.py`, `plugins/capabilities/litellm/`,
`templates/` und `deploy/`. Die älteren Diagramme auf den übrigen Seiten
bleiben als bisherige Dokumentation erhalten; dieser Atlas zeigt das aktuelle
Application-/CapabilityClaim-Modell.
