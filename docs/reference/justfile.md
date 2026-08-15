# Justfile Befehlsreferenz

Die Plattform wird über [`just`](https://github.com/casey/just) gesteuert. Alle Befehle sind in der Datei [`justfile`](file:///home/stefan/Schreibtisch/Git/PG-SKIP-Platform/justfile) im Hauptverzeichnis definiert.

---

## 📜 Alle Befehle im Überblick

| Befehl | Beschreibung | Abhängigkeiten |
| :--- | :--- | :--- |
| `just` | Zeigt eine Liste aller verfügbaren Befehle (`just --list`) | - |
| `just create-local` | Erstellt den lokalen k3d-Cluster und führt das vollständige Setup durch | `_create-cluster`, `setup` |
| `just dev-local` | Startet Skaffold im Entwicklungsmodus mit File-Watcher und Port-Forwards | `env-local` |
| `just deploy-local` | Baut Images und deployt alle Plattform-Manifeste einmalig via Skaffold | `env-local` |
| `just setup` | Führt Bootstrap aus, deployt die Plattform und registriert alle Templates | `bootstrap`, `deploy-local`, `templates` |
| `just bootstrap` | Installiert KRO via Helm, wendet RBAC und AppTemplate-CRDs an | - |
| `just templates` | Registriert/aktualisiert alle Templates aus `templates/*/` im Cluster | - |
| `just start-local` | Startet einen pausierten k3d-Cluster (`skip-local`) | - |
| `just stop-local` | Pausiert den laufenden k3d-Cluster | - |
| `just restart-local` | Startet den k3d-Cluster neu | - |
| `just delete-local` | Löscht den lokalen k3d-Cluster vollständig | - |
| `just reset-local` | Löscht den Cluster und baut ihn komplett neu auf (`delete-local` + `create-local`) | `delete-local`, `create-local` |
| `just nuke` | Alias für `reset-local` | `reset-local` |
| `just status` | Gibt den Status von KRO Pods, ResourceGraphDefinitions und AppTemplates aus | - |
| `just docs-start` | Startet den lokalen Dokumentationsserver (`mkdocs serve`) unter `http://localhost:8001/PG-SKIP-Platform/` | - |
| `just docs-stop` | Beendet den laufenden MkDocs-Dokumentationsserver | - |
| `just docs-clean` | Löscht das generierte `site/`-Verzeichnis | `docs-stop` |
| `just env-local` | Erstellt `infra/deploy/overlays/local/.env` aus `.env.example`, falls noch nicht vorhanden | - |

---

## 💡 Anwendungsbeispiele

### 1. Frisches Setup starten
```bash
just create-local
```

### 2. Entwicklungsumgebung mit Live-Reload starten
```bash
just dev-local
```

### 3. Neues Template im Cluster registrieren
```bash
# Nachdem du Dateien unter templates/<dein-template>/ angelegt hast:
just templates
```

### 4. Dokumentation live bearbeiten und ansehen
```bash
just docs-start
```
Öffne [http://localhost:8001/PG-SKIP-Platform/](http://localhost:8001/PG-SKIP-Platform/) im Browser.
