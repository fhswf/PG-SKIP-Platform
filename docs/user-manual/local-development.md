# Lokale Entwicklungsumgebung

Die lokale Entwicklungsumgebung ermöglicht es, Änderungen an der SKIP-Plattform auf dem eigenen Rechner zu entwickeln und zu testen, ohne den gemeinsam genutzten Server zu verändern. Dazu wird mit k3d ein Kubernetes-Cluster in Docker eingerichtet, in dem die Plattform und ihre benötigten Dienste laufen. Tilt unterstützt die Entwicklung, indem es Codeänderungen in die laufende Umgebung überträgt und bei Bedarf Container-Images neu baut.

!!! note "Stand der Anleitung"
    In Bearbeitung - Die Anleitung muss noch einmal geprüft und entsprechend überarbeitet werden!

## Voraussetzungen

Die folgenden Werkzeuge werden auf dem eigenen Rechner benötigt:

| Werkzeug | Zweck |
| :--- | :--- |
| **Git** | Repository klonen und Änderungen verwalten |
| **Docker** | Lokalen Cluster ausführen und Container-Images bauen |
| **k3d** | K3s-Cluster innerhalb von Docker erstellen |
| **kubectl** | Lokalen Cluster prüfen und verwalten |
| **Helm** | Infrastruktur- und Plattformkomponenten bereitstellen |
| **GNU Make** | Das Installationsskript über `make setup-local` aufrufen |
| **Tilt** | Entwicklungsumgebung starten und Codeänderungen übernehmen |

Zusätzlich wird Internetzugang benötigt, um Container-Images,
Helm-Charts und Abhängigkeiten abzurufen. Die lokalen Ports
`8080` für den Plattformzugriff und `5001` für die Container Registry
müssen verfügbar sein.

!!! note "Windows mit WSL"
    Führe die Befehle innerhalb deiner Linux-Umgebung aus.
    Bei Verwendung von Docker Desktop muss die WSL-Integration für
    diese Umgebung aktiviert sein. Prüfe mit `docker info`,
    ob der Docker-Daemon erreichbar ist.

Für Tests und Werkzeuge, die direkt auf dem eigenen Rechner statt
in Containern ausgeführt werden, werden zusätzlich `uv` und eine
passende Python-Version sowie für das Frontend Node.js und npm benötigt.

## Schritt 1: Repository vorbereiten

Verwende einen aktuellen Implementierungsstand der Plattform.
Ein älterer Dokumentationsbranch kann abweichende Skripte und
Verzeichnisstrukturen enthalten.

Für einen neuen Arbeitsordner:

```bash
git clone https://github.com/fhswf/PG-SKIP-Platform.git
cd PG-SKIP-Platform
```

Führe die folgenden Befehle aus dem Projektverzeichnis aus.

## Schritt 2: Lokale Konfiguration anlegen

Erstelle die lokale Umgebungsdatei aus der Vorlage, sofern noch
keine `.env` vorhanden ist:

```bash
cp example.env .env
```

Passe die Werte in `.env` an. Die Datei enthält unter anderem
Schlüssel für Authentik, LiteLLM, die OIDC-Anbindung, Silo und Qdrant.
Die mitgelieferten `changeme`-Werte sind Platzhalter und müssen
durch eigene Werte ersetzt werden.

## Schritt 3: Lokalen Cluster und Plattform einrichten

Starte die Einrichtung:

```bash
make setup-local
```

Das Installationsskript führt folgende Schritte aus:

- Den k3d-Cluster `skip-local` erstellen beziehungsweise starten.
- Bei der Clustererstellung eine lokale Container Registry einrichten.
- KRO und die gemeinsamen Infrastrukturkomponenten über Helm installieren.
- Die Images für SKIP API, SKIP Web und Capability-Operator bauen
  und in die lokale Registry übertragen.
- Die eigenen Plattformdienste im Namespace `skip-control-plane`
  bereitstellen.

Prüfe anschließend den verwendeten Kubernetes-Kontext und
den Zustand des Clusters:

```bash
kubectl config use-context k3d-skip-local
kubectl get nodes
kubectl get pods -A
```

Die erste Bereitstellung kann einige Minuten dauern.
Ein erfolgreich beendetes Installationsskript bedeutet noch nicht,
dass sämtliche Dienste bereits betriebsbereit sind.

## Schritt 4: Entwicklung mit Tilt starten

Starte Tilt im Projektverzeichnis:

```bash
tilt up
```

Tilt verwendet eigene Entwicklungs-Images und übernimmt Änderungen
an den eingebundenen Quellcodeverzeichnissen in die laufenden Container.
Bei bestimmten Änderungen, beispielsweise an Abhängigkeiten,
werden Images neu gebaut.

Die Plattformoberfläche ist unter folgender Adresse vorgesehen:

```text
http://skip.localhost:8080
```

Während Tilt läuft, wird die API zusätzlich über einen Port-Forward
bereitgestellt:

```text
http://localhost:8000/docs
```

!!! note "Weitere Einrichtung"
    Die Bereitstellung der Dienste allein richtet noch nicht alle
    Benutzerzugänge und Modellzugriffe ein. Die erforderlichen Schritte
    für Authentik und LiteLLM werden nach dem vollständigen Test
    dieser Anleitung ergänzt.