# Angebotsprozess

Der MVP führt von Kundendokumenten über eine prüfbare Anforderungsliste zu drei
Exporten: Angebot (DOCX), technische Beschreibung (DOCX) und Materialvorschlag
(XLSX). Die Daten und Analyse-Jobs liegen persistent in SQLite unter `DATA_DIR`.

## Aufbau des Anwendungscodes

```text
app/
  main.py          App-Factory und Zusammenbau der Anwendung
  config.py        Umgebungsvariablen und Einstellungen
  db.py            SQLite-Verbindungen und Schema
  processing.py    ProcessingService: Hintergrundverarbeitung und Exporte
  documents/       extraction, generation, editor, templates, sources
  catalog/         imports, matching
  calculation/     structured, selection
  intelligence/    analysis, explanation, technical, workflow
  web/             context, processes, library, templates, offers
```

`create_app` in `main.py` richtet die Anwendung ein und registriert die
HTTP-Endpunkte der einzelnen Webbereiche. Der `ProcessingService` bündelt die
Verarbeitung aller Kundendokumente und die Erstellung beziehungsweise
Aktualisierung der Exporte. Berechnung, Katalogimport und Dokumentverarbeitung
liegen in eigenen Fachpaketen; die Webmodule verbinden diese mit den Formularen.
Die Benutzerzuordnung verwenden alle geschützten Endpunkte gemeinsam über
`AppContext.user` als FastAPI-Abhängigkeit. DOCX-Uploads, Jobanlage und
Excel-Formatierung nutzen ebenfalls gemeinsame Hilfsfunktionen.

Prompts und Antwortprüfung für die Anforderungsanalyse liegen in
[app/intelligence/analysis.py](app/intelligence/analysis.py), die LLM-Erklärung
der berechneten Preise in
[app/intelligence/explanation.py](app/intelligence/explanation.py).
Die technische Beschreibung formuliert
[app/intelligence/technical.py](app/intelligence/technical.py) aus den technischen
Ausgangstexten und dem gewählten Lieferumfang. Die formulierte Fassung wird
getrennt gespeichert; bearbeitete Ausgangstexte bleiben erhalten. Die Cacheprüfung
berücksichtigt Eingangsdaten und Schreibprompt. Dokumentdownloads führen keinen
Modellaufruf aus.
Die Zahlen und Formeln berechnet weiterhin die App. HTML-Vorlagen und statische
Dateien liegen unverändert in `app/templates` und `app/static`.

Kalkulationsdaten stammen ausschließlich aus dem versionierten XLSX-Schema
`angebot_kalkulation` 1.0.0 mit den Dateitypen MATERIAL und KALKULATION.
Import und Berechnung älterer flacher Tabellen sowie die manuelle Einzelkalkulation
sind entfernt. Historische Dateien und Daten werden nicht gelöscht.
Der Container-Einstieg und der lokale Start bleiben `app.main:app`.

## Lokal starten

```sh
cd angebotsprozess/image
python -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.txt
DATA_DIR=./data uvicorn app.main:app --reload
```

Ohne `LITELLM_API_KEY` verwendet die App bewusst die lokale regelbasierte
Extraktion. Für KI-Analyse werden `LITELLM_BASE_URL`, `LITELLM_API_KEY` und
`LITELLM_MODEL` gesetzt. Der Endpunkt muss OpenAI-kompatibel sein.
Erfolgreiche LLM-Ergebnisse werden nicht heuristisch um weitere Anforderungen
ergänzt. Das regelbasierte Ersatzverfahren greift nur für fehlgeschlagene
Dokumentabschnitte; Quellenzuordnung und Antwortprüfung bleiben aktiv.

Die Legacy-RGD setzt `llmEnabled=true`, den Gateway-Endpunkt
`http://litellm.platform-system.svc.cluster.local:4000` und den Modellalias
`chat-model` als Standards. `llmEnabled=false` deaktiviert LLM-Aufrufe.
Der Key bleibt optional und wird aus einem Secret im App-Namespace gelesen:
Ein gesetztes `llmCredentialsSecret` verwendet den Schlüssel `api-key`;
andernfalls wird ein vorhandenes `litellmSecretRef.name/key` übernommen
(Schlüsselstandard `api-key`). Ohne beide Angaben gilt
`<Release-Name>-litellmsecretref` mit `api-key`. Fehlt das Secret, startet die
Anwendung mit dem regelbasierten Fallback. Echte Schlüssel gehören nicht ins
Repository.

Der bisherige Cluster besitzt weder CapabilityClaim-CRD noch Capability-Operator;
die Legacy-Vorlagen erzeugen deshalb keinen Key automatisch. `chat-model` nutzt
hier Ollama. `mistral-small` oder andere Modellnamen müssen im Gateway mit
passendem Anbieterzugang eingerichtet sein. Das separate `template.yaml` ist
für die moderne Plattform mit automatischer Capability-Bereitstellung vorgesehen.

Unterstützte Uploads: PDF, DOCX, XLSX, CSV, TXT/Markdown, EML und gängige
Bildformate. OCR benötigt Tesseract; das Container-Image bringt Deutsch und
Englisch bereits mit.

DOCX-Vorlagen können `{{KUNDE}}`, `{{PROJEKT}}`, `{{ANGEBOTSNUMMER}}`,
`{{WAEHRUNG}}` und `{{LIEFERTERMIN}}` enthalten.

## E-Mail-Versand

E-Mail-Entwürfe lassen sich ohne SMTP-Konfiguration speichern. Für den tatsächlichen,
explizit zu bestätigenden Versand werden `SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM` und
optional `SMTP_USERNAME`, `SMTP_PASSWORD` sowie `SMTP_STARTTLS` gesetzt. XLSX-Dateien
werden serverseitig nicht als Kundenanhang akzeptiert.

Das Plattform-Template setzt derzeit keine SMTP-Zugangsdaten; Versand ist nur
über Mailserver ohne Authentifizierung möglich.

## Cluster

Aus dem Repository-Hauptordner das Image bauen und in den lokalen k3d-Cluster
laden (bei anderem Clusternamen `skip-local` ersetzen):

```powershell
docker build -t angebotsprozess:dev angebotsprozess/image
k3d image import angebotsprozess:dev -c skip-local
```

Die Plattform deployt die App über `../template.yaml`; der Parameter `image`
(erweitert) muss dabei auf `angebotsprozess:dev` zeigen. Die App hat keine
eigene Anmeldung und wird deshalb nicht per Ingress veröffentlicht. Zugriff:

```powershell
kubectl -n <namespace> port-forward svc/<app>-web 8080:8080
```

Für die vollständige Anleitung siehe `../README.md`.
