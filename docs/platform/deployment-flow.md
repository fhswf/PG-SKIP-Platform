# Deploy-Ablauf

Dieses Kapitel beschreibt den technischen Ablauf einer Anwendungsbereitstellung auf der SKIP Plattform – vom Eingang der Anfrage am Backend (`skip-api`) über das Rendering des `AppTemplate` bis zur asynchronen Ausführung durch KRO und den `capability-operator`.

---

## Gesamtübersicht (Sequenzdiagramm)

```mermaid
sequenceDiagram
    autonumber
    participant Web as skip-web
    participant API as skip-api
    participant Auth as Authentik
    participant K8s as Kubernetes API
    participant KRO as KRO Controller
    participant Op as capability-operator

    Web->>API: POST /api/apps (template, name, namespace, values)
    API->>API: 1. Namespace-Rechte & App-Namen prüfen
    API->>API: 2. AppTemplate laden, Parameter validieren & Referenzen auflösen
    API->>API: 3. Entitlements prüfen (App-Limit, CPU, RAM, Capability-Klassen)
    API->>K8s: 4. Prüfen ob App bereits existiert & ggf. Namespace user-<name> anlegen
    API->>K8s: 5. Dry-Run für alle Application-Instanzen (kro.run/v1alpha1)
    API->>K8s: 6. Application-Instanzen (<app>-<komponente>) erstellen
    API->>K8s: 7. CapabilityClaims (<app>-<capability>) mit ownerReferences erstellen
    API->>Auth: 8. Gruppe app-<namespace>-<name> anlegen & Ersteller hinzufügen
    API-->>Web: HTTP 201 Created (Deployment-Status: Deploying)

    par Asynchrone Workload-Orchestrierung
        K8s->>KRO: Watch Event (Application CR)
        KRO->>K8s: ServiceAccount, PVC, Service, Ingress, Deployment anlegen
    and Asynchrone Capability-Provisionierung
        K8s->>Op: Watch Event (CapabilityClaim CR)
        Op->>K8s: Externe Zugangsdaten erzeugen & Secret <claim>-credentials anlegen
    end
```

---

## Die Bereitstellungsphasen im Detail

### Phase 1: Vorvalidierung und Namespace-Autorisierung
Sobald `POST /api/apps` in `KubernetesDeployService.deploy()` (`apps/skip-api/deploy/service.py`) aufgerufen wird, prüft das Backend die Rahmenbedingungen:

- **Namespace-Berechtigung**: Der Ziel-Namespace muss in der Menge der erlaubten Namespaces des Benutzers liegen (`user-<username>` oder eine freigeschaltete Gruppe des Benutzers; Mitglieder von `skip-admins` dürfen in alle konfigurierten Namespaces deployen).
- **Namenskonvention**: Der gewünschte Anwendungsname muss dem regulären Ausdruck `^[a-z0-9]([-a-z0-9]{0,44}[a-z0-9])?$` entsprechen (maximal 46 Zeichen, damit zusammen mit dem Komponentennamen das Kubernetes-Limit von 63 Zeichen für DNS-Labels eingehalten wird).

### Phase 2: Template-Rendering und Referenzauflösung
Das Modul `apps/skip-api/deploy/render.py` übersetzt das gewählte `AppTemplate` zusammen mit den Benutzereingaben (`values`) in konkrete Instanzpläne (`RenderedApplication`):

1. **Parameterprüfung (`coerce_values`)**:
   - Unbekannte Parameter, die nicht in `spec.parameters` des Templates deklariert sind, werden mit HTTP `422` abgewiesen.
   - Fehlende Werte werden durch den im Template hinterlegten `default`-Wert ersetzt; fehlt ein Pflichtparameter (`required: true`), schlägt die Validierung fehl.
   - Alle Werte werden in ihren Zieltyp (`string`, `integer`, `number`, `boolean`, `enum`) überführt und gegen Grenzen (`minimum`, `maximum`), Enum-Listen (`values`) oder reguläre Ausdrücke (`pattern`) geprüft.
2. **Auflösung von Platzhaltern (`Renderer`)**:
   Innerhalb des gesamten Templates werden Ausdrücke der Form `${...}` aufgelöst:
   - `${parameters.<name>}` liefert den validierten Parameterwert.
   - `${parameters.<enumName>.<zusatzfeld>}` liest beliebige Zusatzattribute des gewählten Enum-Eintrags aus (beispielsweise Image-Tags oder CPU-/Speicherprofile wie `${parameters.size.resources}`).
   - `${app.name}` und `${app.namespace}` liefern den Namen und den Ziel-Namespace der Anwendung.
   - `${components.<name>.host}` und `${components.<name>.ports.<portName>}` liefern den internen Kubernetes-Service-Hostnamen (`<app>-<komponente>`) bzw. die Portnummer einer anderen Komponente derselben Anwendung.
3. **Auswertung bedingter Capabilities (`when`)**:
   Jede unter `spec.capabilities` definierte Dienstanforderung kann eine Bedingung (z. B. `when: ${parameters.llmAccess}`) besitzen. Nur wenn diese Bedingung zu `true` ausgewertet wird, erzeugt der Renderer einen `ClaimPlan` (`<app>-<capability>`) und prüft, ob der angeforderte `type` in den unterstützten `CAPABILITY_TYPES` (`llm-access`, `vector-db`) enthalten ist.
4. **Komponenten- und Secret-Binding**:
   Für jede Komponente in `spec.components` wird die Spezifikation der `Application`-Ressource aufgebaut. Ist ein `binding` auf eine aktive Capability vorhanden, fügt der Renderer automatisch Umgebungsvariablen mit `valueFrom.secretKeyRef` auf das zukünftige Secret `<app>-<capability>-credentials` (Schlüssel `endpoint`, `api-key`, `collection-prefix`) hinzu.
5. **Ingress- und URL-Berechnung (`AppsUrlSettings`)**:
   Exponiert eine Komponente einen HTTP-Port (`expose.type == "http"`), aktiviert der Renderer das Ingress-Feld der Komponente:
   - Die erste HTTP-Komponente erhält den Haupt-Hostnamen `<app>.<namespace>.<APPS_DOMAIN>`.
   - Weitere HTTP-Komponenten derselben Anwendung erhalten `<app>-<komponente>.<namespace>.<APPS_DOMAIN>`.

```mermaid
flowchart LR
    T["AppTemplate<br/>(template.yaml)"] --> R["Renderer<br/>(deploy/render.py)"]
    V["Benutzerwerte<br/>(values)"] --> R
    R --> C1["ComponentPlan 1<br/>(&lt;app&gt;-&lt;komponente1&gt;)"]
    R --> C2["ComponentPlan N<br/>(&lt;app&gt;-&lt;komponenteN&gt;)"]
    R --> CL["ClaimPlans<br/>(&lt;app&gt;-&lt;capability&gt;)"]
```

### Phase 3: Kontingent- und Konfliktprüfung
Vor dem Schreibzugriff auf Kubernetes führt `skip-api` zwei weitere Prüfungen durch:

- **Entitlements (`check_deployment`)**: Summiert die CPU- und Memory-Limits aller gerenderten Komponenten und gleicht sie zusammen mit der aktuellen Anzahl eigener Apps und den angeforderten Capability-Klassen gegen die Berechtigungen des Benutzers ab. Bei Überschreitung wird HTTP `403` zurückgegeben.
- **Duplikatprüfung**: Existieren im Ziel-Namespace bereits `Application`-Instanzen mit dem Label `platform.skip.de/app=<name>`, bricht das Backend mit HTTP `409 Conflict` ab.

### Phase 4: Namespace-Initialisierung, Dry-Run und Transaktionales Anlegen
1. **On-Demand User-Namespace**: Handelt es sich beim Ziel-Namespace um den persönlichen Namespace `user-<username>` und existiert dieser noch nicht, legt `skip-api` ihn über die Kubernetes `CoreV1Api` an.
2. **Kubernetes Dry-Run**: Alle geplanten `Application`-Manifeste werden zunächst mit `dry_run="All"` an den Kubernetes API-Server gesendet. Dadurch stellt der API-Server sicher, dass sämtliche Felder dem OpenAPI-Schema der von KRO generierten `Application`-CRD entsprechen, bevor die erste Ressource tatsächlich geschrieben wird.
3. **Erstellen und Rollback-Schutz**:
   - `skip-api` legt nacheinander alle `Application`-Instanzen an.
   - Anschließend werden die `CapabilityClaim`-Ressourcen erstellt. Jeder Claim erhält in `metadata.ownerReferences` die UIDs aller zuvor angelegten `Application`-Instanzen dieser Anwendung.
   - Tritt während dieser Schritte ein Fehler auf, löscht `skip-api` im `except`-Block sofort alle bereits erstellten `Application`-Instanzen wieder, sodass keine unvollständigen Bereitstellungen im Cluster verbleiben.
4. **Authentik-App-Gruppe**: Ist Authentik konfiguriert, legt `skip-api` die Gruppe `app-<namespace>-<name>` an und trägt den Ersteller als erstes Mitglied ein.

---

## Metadaten und Labels im Cluster

Alle von `skip-api` erzeugten Ressourcen werden einheitlich über Labels gekennzeichnet:

| Label | Ressource | Bedeutung |
| :--- | :--- | :--- |
| `platform.skip.de/app` | `Application`, `CapabilityClaim` | Name der Gesamtanwendung (dient zur Gruppierung aller Komponenten einer App) |
| `platform.skip.de/component` | `Application` | Name der Komponente innerhalb des Templates |
| `platform.skip.de/template` | `Application`, `CapabilityClaim` | Name des verwendeten `AppTemplate` |
| `platform.skip.de/owner` | `Application`, `Namespace` | Bereinigter Benutzername des Erstellers |
| `platform.skip.de/managed-by` | `Namespace` | Kennzeichnet von der Plattform angelegte User-Namespaces (`skip-platform`) |
| `platform.skip.io/capability` | `CapabilityClaim` | Name der Capability aus dem Template |

---

## Status-Aggregation bei Multi-Komponenten-Apps

Da eine Anwendung aus mehreren `Application`-Instanzen bestehen kann, fasst `skip-api` bei Abfragen (`GET /api/apps` und `GET /api/apps/{template}/{namespace}/{name}`) alle Instanzen mit demselben Label `platform.skip.de/app` zusammen.

Für jede einzelne Komponente wird anhand des von KRO geschriebenen `.status`-Objekts die Phase ermittelt:

1. **`Failed`**: `status.state == "Failed"` oder eine Condition meldet `status: "False"` mit einem Fehlergrund (d. h. `type` ist `Failed`/`Error` oder `type` ist `Ready` mit einem Grund außerhalb von `Progressing`, `Reconciling`, `Pending`, `Creating`).
2. **`Running`**: `availableReplicas` (bzw. `readyReplicas`) ist größer als `0`, `status.state == "Active"` oder die Condition `Ready` steht auf `True`.
3. **`Deploying`**: In allen übrigen Fällen (Ressourcen befinden sich noch im Aufbau).

Aus den Einzelphasen der Komponenten berechnet `skip-api` den Gesamtstatus der Anwendung:

```mermaid
flowchart TD
    Start["Komponenten-Status auswerten"] --> HasFailed{"Mindestens eine Komponente<br/>in Phase Failed?"}
    HasFailed -->|Ja| AppFailed["Gesamtstatus: Failed<br/>(mit Fehlermeldung der Komponente)"]
    HasFailed -->|Nein| HasDeploying{"Mindestens eine Komponente<br/>in Phase Deploying?"}
    HasDeploying -->|Ja| AppDeploying["Gesamtstatus: Deploying<br/>(Ressourcen werden initialisiert)"]
    HasDeploying -->|Nein| AppRunning["Gesamtstatus: Running<br/>(Anwendung betriebsbereit)"]
```

---

## Ablauf beim Löschen einer Anwendung

Beim Aufruf von `DELETE /api/apps/{template}/{namespace}/{name}` läuft die Bereinigung in drei Schritten ab:

1. **Berechtigungsprüfung**: `skip-api` stellt sicher, dass der Aufrufer entweder der Owner (`platform.skip.de/owner`) oder Mitglied der Gruppe `skip-admins` ist.
2. **Kaskadierendes Löschen in Kubernetes**: `skip-api` löscht alle `Application`-Instanzen der Anwendung.
   - KRO entfernt daraufhin automatisch `Deployment`, `Service`, `Ingress`, `PersistentVolumeClaim` und `ServiceAccount`.
   - Da alle `Application`-Instanzen als `ownerReferences` im `CapabilityClaim` eingetragen waren, löst die Kubernetes Garbage Collection nach dem Entfernen der letzten Instanz automatisch die Löschung des `CapabilityClaim` aus.
   - Der `capability-operator` führt seinen `on.delete`-Handler aus, widerruft die externen Zugangsdaten in LiteLLM bzw. Qdrant und gibt den Claim samt `<claim>-credentials`-Secret zur endgültigen Löschung frei.
3. **Bereinigung in Authentik**: `skip-api` löscht die zugehörige Freigabegruppe `app-<namespace>-<name>` über die Authentik REST-API.
