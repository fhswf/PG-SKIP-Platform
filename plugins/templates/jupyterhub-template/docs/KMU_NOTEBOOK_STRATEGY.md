# KMU-Notebook-Strategie

## Warum KMU JupyterHub/Notebooks brauchen können

Für KMU ist JupyterHub besonders sinnvoll, wenn Datenarbeit wiederholbar, teilbar und kontrollierbar werden soll, ohne dass jeder Fachbereich lokal Python, Bibliotheken und Zugänge selbst installieren muss.

Typische Einsatzfelder:

1. **Controlling und Reporting**
   - Excel-/CSV-Auswertungen automatisieren
   - KPI-Reports wiederholbar erzeugen
   - Management-Auswertungen nachvollziehbar dokumentieren

2. **Vertrieb und Planung**
   - Absatztrends analysieren
   - Forecasts erstellen
   - Angebots- und Preisanalysen vorbereiten

3. **Einkauf und Lager**
   - Bestandsreichweiten berechnen
   - Meldebestände und Sicherheitsbestände ableiten
   - Lieferanten- und Preisentwicklung analysieren

4. **Produktion und Qualitätsmanagement**
   - Ausschuss, Reklamationen, Prüfwerte analysieren
   - Klassifikationsmodelle vorbereiten
   - Bilddaten für Vision AI strukturieren

5. **Service und Support**
   - Tickets/Reklamationen clustern
   - Textdaten auswerten
   - Supportwissen für spätere RAG-Systeme vorbereiten

6. **Schulung und Enablement**
   - Python-/KI-Grundlagen vermitteln
   - Fachbereiche ohne lokale Entwicklungsumgebung schulen
   - standardisierte Übungsnotebooks bereitstellen

## Design-Entscheidungen im Template

Das Template unterscheidet bewusst zwischen:

- **Deployment-Konfiguration**: Ressourcen, Storage, Auth, Datenquellen, Netzwerk, Image, Pakete
- **Endnutzer-Nutzung**: Auswahl passender Notebook-Vorlagen nach App-Start

Für KMU ist der Vor-Deployment-Teil wichtig, weil dort entschieden wird:

- Wie teuer/ressourcenintensiv darf das Workspace werden?
- Wer darf zugreifen?
- Welche Datenquellen sind erlaubt?
- Bleiben Notebooks persistent gespeichert?
- Wird Internetzugriff erlaubt?
- Gibt es vorgefertigte Notebook-Templates für Fachbereiche?

## Empfohlene Default-Konfiguration

Für einen typischen KMU-PoC:

- `business_use_case = machine-learning`
- `runtime_image = quay.io/jupyter/datascience-notebook:latest`
- `package_bundle = machine-learning-classic`
- `default_user_profile = standard-kmu`
- `cpu_guarantee = 1`
- `cpu_limit = 4`
- `memory_guarantee = 2Gi`
- `memory_limit = 8Gi`
- `storage_mode = per-user-pvc`
- `user_storage_size = 20Gi`
- `shared_data_storage_size = 50Gi`
- `idle_culling = enabled`
- `cull_idle_timeout_minutes = 60`
- `network_policy = internal-sources-only`
- `auth_mode = platform-sso-oauth`

## Was bewusst nicht im Template gelöst wird

- echte Authentifizierung
- Secret-Verwaltung
- Kubernetes-Ressourcen
- JupyterHub Helm-Chart Rendering
- echte Notebook-Launcher-UI
- echte Datenbankverbindungen
- echte GPU-Erkennung
- produktive Backups

Diese Punkte gehören zur Plattformebene.
