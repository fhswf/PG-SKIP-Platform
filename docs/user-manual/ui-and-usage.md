# Oberfläche und Bedienung

Die Bedienung der SKIP Plattform erfolgt über die Web-Oberfläche `skip-web` (lokal erreichbar unter `http://localhost:8080`).

---

## 1. Anmeldung (`/login`)

Alle geschützten Routen erfordern eine authentifizierte Sitzung über Authentik (OIDC / OAuth2).

1. Beim Aufruf der Plattform ohne gültige Sitzung erfolgt eine Weiterleitung auf `/login`.
2. Über die Schaltfläche zur Authentik-Anmeldung wird der OIDC-Handshake eingeleitet.
3. Nach erfolgreicher Anmeldung in Authentik (z. B. lokal als `max.mustermann` / `Start123!` oder `akadmin` / `AdminPw`) leitet der Identity Provider zurück zur Plattform.

Über die Umgebungsvariable `AUTH_DIRECT_REDIRECT=true` kann die Login-Landingpage übersprungen und direkt auf Authentik weitergeleitet werden.

---

## 2. Template-Katalog (`/templates`)

Der Template-Katalog listet alle in der Plattform registrierten `AppTemplate`-Definitionen als Kartenansicht auf.

- **Filterung**: Templates lassen sich nach Kategorien (z. B. `data-science`, `ai`, `sales`, `service`), Schlagwörtern (`python`, `notebook`, `yolo`) sowie Reifegrad (`experimental`, `beta`, `stable`) filtern.
- **Detailansicht**: Jede Karte zeigt Anzeigename, Version, Autor, Kurzbeschreibung und optional eine ausführliche Markdown-Dokumentation.
- **Auswahl**: Ein Klick auf ein Template öffnet das zugehörige Konfigurationsformular (`/deploy/[id]`).

---

## 3. Anwendung konfigurieren und deployen (`/deploy/[id]`)

Das Deployment-Formular wird dynamisch aus dem `parameters`-Schema des gewählten Templates generiert:

1. **Instanzname**: Eindeutiger Bezeichner der Anwendung im Ziel-Namespace (Kleinbuchstaben, Ziffern und Bindestriche gemäß DNS-Label-Konvention).
2. **Ziel-Namespace**: Das Dropdown listet ausschließlich Namespaces, für die der angemeldete Benutzer berechtigt ist:
   - Persönlicher Namespace `user-<username>` (wird beim ersten Deployment automatisch angelegt).
   - Zugewiesene Gruppen-Namespaces (z. B. `team-data`), sofern eine entsprechende Gruppenmitgliedschaft in Authentik besteht.
3. **Parameter**:
   - **Auswahlfelder (Enums)**: Dropdown-Listen, z. B. für Ressourcenprofile (`small`, `medium`, `large`) oder Image-Varianten.
   - **Text- und Zahlenfelder**: Validierte Eingaben (z. B. Speichergrößen wie `5Gi` gemäß Regex-Muster).
   - **Boolean-Schalter**: Aktivieren oder Deaktivieren optionaler Funktionen (z. B. LLM-Zugang).
   - **Erweiterte Einstellungen**: Optionale Parameter mit `advanced: true` sind in einem einklappbaren Bereich gruppiert.
4. **Deployment starten**: Mit **Deploy** übermittelt das Frontend die Konfiguration an `POST /api/apps`.

---

## 4. Deployments und App-Sharing (`/deployments`)

Die Deployments-Ansicht verwaltet alle eigenen sowie von anderen Benutzern freigegebenen Anwendungsinstanzen.

### Status-Phasen

| Phase | Bedeutung |
| :--- | :--- |
| `Deploying` | Ressourcen werden von KRO erzeugt; Pods oder Capability-Secrets initialisieren sich. |
| `Running` | Alle Komponenten der Anwendung melden verfügbare Replicas $\ge 1$. |
| `Failed` | Eine Kubernetes-Condition meldet einen Fehler; die Ursache wird in der Ansicht ausgegeben. |

### Funktionen im Workspace

- **Rollen-Kennzeichnung**: Badges unterscheiden zwischen `Owner` (Ersteller der Instanz) und `Mitglied` (freigegebener Benutzer).
- **Anwendung öffnen**: Sobald die Anwendung den Status `Running` erreicht und einen HTTP-Ingress besitzt, führt die Schaltfläche **Öffnen** direkt zur Anwendungs-URL (lokal `http://<app>.<namespace>.apps.localhost:8080`).
- **Teilen (App-Sharing)**: Besitzer können über **Teilen** weitere in Authentik registrierte Benutzer zur App-Gruppe (`app-<namespace>-<name>`) hinzufügen. Freigegebene Benutzer sehen die Instanz unmittelbar in ihrer eigenen `/deployments`-Ansicht (lesender Zugriff bzw. Nutzung, kein Löschen).
- **Löschen (Uninstall)**: Besitzer können eine Instanz über die Löschfunktion entfernen. Dabei werden alle zugehörigen Kubernetes-Ressourcen, Token-Secrets, `CapabilityClaim`s sowie die Authentik-App-Gruppe entfernt.

---

## 5. Dateimanager und Home-Verzeichnis (`/storage`)

Der Dateimanager stellt eine Weboberfläche für den S3-kompatiblen Objektspeicher bereit.

- **Persönliches Home-Verzeichnis**: Jeder Benutzer verfügt über einen isolierten Bereich unter `home/<username>/` (Reiter *Meine Dateien*).
- **Dateioperationen**:
  - Direkter Upload und Download via AWS SigV4 Presigned URLs (ohne Datenverkehr über das Backend).
  - Anlegen von Unterordnern und Navigation über Breadcrumbs.
  - Löschen von Dateien und Ordnern.
- **Dateifreigaben**:
  - Einzelne Dateien oder vollständige Ordner lassen sich für andere Benutzer (über den Benutzernamen) oder für Teams (über den Teamnamen) freigeben.
  - Empfangene Freigaben erscheinen im Reiter *Für mich freigegeben* und können dort durchsucht und heruntergeladen werden.

---

## 6. Self-Service Teams (`/teams`)

Über `/teams` können Benutzer eigenständig Arbeitsgruppen für gemeinsame Projekte oder Dateifreigaben verwalten.

- **Team erstellen**: Authentifizierte Benutzer legen ein neues Team an (Präfix `team-` wird automatisch ergänzt, z. B. `team-ki-forschung`). Der Ersteller erhält die Rolle `Owner`.
- **Mitglieder verwalten**: Der Team-Besitzer (sowie `skip-admins`) kann über eine Autocomplete-Suche registrierte Plattformbenutzer einladen oder entfernen.
- **Team verlassen / auflösen**: Reguläre Mitglieder können ein Team eigenständig verlassen. Der Besitzer oder ein Administrator kann das Team vollständig auflösen.
