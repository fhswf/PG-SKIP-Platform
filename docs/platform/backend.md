# Backend (`skip-api`)

Das Backend `skip-api` (`apps/skip-api/`) ist eine in Python 3.13 entwickelte **FastAPI**-Anwendung. Es bildet die zentrale **Control Plane** der SKIP Plattform und vermittelt zwischen dem Web-Frontend (`skip-web`), dem Identity Provider (Authentik), dem S3-Objektspeicher und dem Kubernetes API-Server.

---

## Modulare Architektur

Das Backend ist nach Fachdomänen in eigenständige Pakete gegliedert. Jedes Paket trennt klar zwischen HTTP-Routing (`api.py`), Geschäftslogik (`service.py`), Datenübertragungsobjekten (`dtos.py`) und domänenspezifischen Fehlerklassen (`errors.py`).

```mermaid
flowchart TB
    Main["main.py (FastAPI Application & Lifespan)"]

    subgraph Modules["Fachmodule in apps/skip-api"]
        Auth["auth/<br/>OIDC, Authentik-Client,<br/>Namespace-Regeln, Entitlements"]
        Templates["templates/<br/>Katalog, Schema-Generator,<br/>Local- & GitHub-Loader"]
        Deploy["deploy/<br/>Template-Renderer,<br/>KubernetesDeployService, App-Sharing"]
        Storage["storage/<br/>S3-Home-Isolation,<br/>Freigaberegister, Presigned URLs"]
        Teams["teams/<br/>Self-Service Teams<br/>via Authentik-Gruppen"]
    end

    subgraph External["Externe Systeme"]
        Authentik["Authentik<br/>(JWKS & REST API v3)"]
        GitHub["Dateisystem / GitHub API<br/>(Template-Quellen)"]
        K8s["Kubernetes API-Server<br/>(Application & CapabilityClaim)"]
        S3["S3 / MinIO<br/>(Bucket: skip-storage)"]
    end

    Main --> Auth
    Main --> Templates
    Main --> Deploy
    Main --> Storage
    Main --> Teams

    Deploy --> Auth
    Deploy --> Templates
    Storage --> Auth
    Teams --> Auth

    Auth -->|JWT-Prüfung & Gruppen| Authentik
    Templates -->|Tarball & YAML| GitHub
    Deploy -->|CustomObjectsApi & CoreV1Api| K8s
    Deploy -->|App-Gruppen| Authentik
    Storage -->|boto3 (SigV4)| S3
    Teams -->|Team-Gruppen| Authentik
```

---

## Verzeichnisstruktur

```text
apps/skip-api/
├── main.py                  # FastAPI-Initialisierung, Kubeconfig-Laden, Router-Registrierung
├── auth/                    # Authentifizierung, Autorisierung & Kontingente
│   ├── api.py               #   Endpunkte: /api/me, /api/namespaces, /api/users, /api/groups
│   ├── authentik.py         #   REST-Client für die Authentik v3 API
│   ├── dtos.py              #   AuthenticatedUser, UserProfile, NamespaceList
│   ├── entitlements.py      #   EntitlementProvider (Limits für Apps, CPU, RAM, Capabilities)
│   ├── oidc.py              #   RS256-JWT-Validierung via JWKS & Lokaler Dev-Fallback
│   └── service.py           #   Berechnung erlaubter Namespaces & Admin-Prüfung
├── templates/               # Template-Katalog & Quellenverwaltung
│   ├── api.py               #   Endpunkte: /api/templates/* und /api/template-sources/*
│   ├── dtos.py              #   TemplateSummary, TemplateDetails, TemplateSourceDto
│   ├── errors.py            #   Template- und Quellen-Ausnahmen
│   ├── model.py             #   Pydantic-Modell für AppTemplate (skip.io/v1alpha1)
│   ├── repository.py        #   InMemoryTemplateSourceRepository
│   ├── service.py           #   FileSystemTemplateService & JSON-Schema-Ableitung
│   ├── source_service.py    #   Laufzeitverwaltung von GitHub- und lokalen Quellen
│   └── sources.py           #   LocalTemplateLoader & GitHubTemplateLoader (Tarball-Cache)
├── deploy/                  # Anwendungsbereitstellung & App-Sharing
│   ├── api.py               #   Endpunkte: /api/apps/*
│   ├── dtos.py              #   DeployRequest, Deployment, ComponentStatus, AppMembers
│   ├── errors.py            #   Conflict-, Forbidden-, NotFound- und Validierungsfehler
│   ├── render.py            #   Parameter-Validierung, Platzhalter-Auflösung & Plan-Erzeugung
│   └── service.py           #   KubernetesDeployService (Dry-Run, Rollback, Status, Sharing)
├── storage/                 # S3-Objektspeicher & Dateifreigaben
│   ├── api.py               #   Endpunkte: /api/storage/*
│   ├── dtos.py              #   StorageOverview, FileInfo, ShareRequest, ShareInfo
│   ├── errors.py            #   StorageAccessDeniedError, ShareNotFoundError
│   └── service.py           #   StorageService (Home-Präfixe, _shares/, Presigned URLs)
├── teams/                   # Self-Service Arbeitsgruppen
│   ├── api.py               #   Endpunkte: /api/teams/*
│   ├── dtos.py              #   TeamCreateRequest, TeamResponse, TeamMember
│   ├── errors.py            #   TeamNotFoundError, TeamAlreadyExistsError, TeamAccessDeniedError
│   └── service.py           #   TeamService (Authentik-Anbindung & Memory-Fallback)
├── user/                    # Internes Benutzermodell & Gruppen-Hierarchien
├── tests/                   # Unit- und Integrationstests (pytest)
├── Dockerfile               # Container-Build auf Basis von Python 3.13-slim
└── pyproject.toml           # Paketdefinition und Abhängigkeiten
```

---

## Die Fachmodule im Detail

### 1. Authentifizierung, Autorisierung und Kontingente (`auth/`)

- **OIDC & JWT-Validierung (`auth/oidc.py`)**:
  - Die FastAPI-Dependency `get_current_user` prüft bei jedem geschützten Request den `Authorization: Bearer <token>`-Header.
  - `PyJWKClient` lädt die öffentlichen Signaturschlüssel von Authentik (`OIDC_JWKS_URL` bzw. `<OIDC_ISSUER_URL>/jwks/`) und hält sie im Cache.
  - Geprüft werden die kryptografische RS256-Signatur sowie das Ablaufdatum (`exp`). Auf eine starre Prüfung von `iss` und `aud` wird bewusst verzichtet, da die Issuer-URL zwischen externem Browser-Aufruf und clusterinternem DNS-Namen abweichen kann.
  - Aus den Token-Claims (`preferred_username`, `email`, `groups`, `sub`) wird das Objekt `AuthenticatedUser` erzeugt.
- **Lokaler Entwicklungs-Fallback**:
  - Ist `SKIP_ENV=local` gesetzt oder `OIDC_ISSUER_URL` leer, akzeptiert `skip-api` Anfragen ohne Bearer-Token über den HTTP-Header `X-User` (Standard: `dev`) und weist dem Benutzer lokal die Gruppen `team-data` und `skip-admins` zu.
- **Live-Gruppenabgleich (`auth/authentik.py`)**:
  - Da ein ausgestelltes JWT neue Gruppenmitgliedschaften (wie frisch geteilte Apps oder neu erstellte Teams) erst nach einer Token-Erneuerung enthält, fragt `skip-api` bei Zugriffsentscheidungen und unter `GET /api/me` die aktuellen Gruppen des Benutzers bei Bedarf direkt über die Authentik REST-API (`/api/v3/core/users/` und `/api/v3/core/groups/`) ab.
- **Namespace-Regeln (`auth/service.py`)**:
  - Jeder Benutzer erhält automatisch Zugriff auf seinen persönlichen Namespace `user-<username>`.
  - Zusätzlich werden alle Gruppen des Benutzers freigeschaltet, die in der Konfigurationsmenge `ALLOWED_NAMESPACES` enthalten sind.
  - Mitglieder der Gruppe `skip-admins` erhalten Zugriff auf ihren persönlichen Namespace sowie auf sämtliche konfigurierten Namespaces.
- **Kontingentprüfung (`auth/entitlements.py`)**:
  - Über das `EntitlementProvider`-Protokoll (`StaticEntitlementProvider`) werden pro Benutzer Grenzwerte für `max_apps`, `max_cpu_per_app`, `max_memory_per_app` und `capability_classes` durchgesetzt.

---

### 2. Template-Katalog und Quellenverwaltung (`templates/`)

- **Einlesen und Validieren (`FileSystemTemplateService`)**:
  - Durchsucht alle konfigurierten Quellen nach `template.yaml`-Dateien und validiert sie gegen das Pydantic-Modell `AppTemplate` (`apiVersion: skip.io/v1alpha1`, `kind: AppTemplate`).
  - Prüft außerdem referenzierte Dateien wie `README.md` (`spec.description.file`) und Logos (`spec.logo.file`) und schützt über `_safe_path()` vor Pfad-Traversal (`../`).
  - Schlägt das Laden einer einzelnen Quelle oder eines einzelnen Templates fehl, wird nur dieses übersprungen und der Fehler protokolliert; der übrige Katalog bleibt verfügbar.
- **Schema- und Formular-Ableitung**:
  - `parameters_to_json_schema()` erzeugt aus `spec.parameters` ein standardkonformes JSON-Schema (inklusive `enum`, `x-enumLabels`, `minimum`, `maximum`, `pattern` und `default`).
  - `parameters_to_form_hints()` liefert dem Frontend Hinweise zur Darstellungsreihenfolge (`order`), zu Anzeigenamen (`labels`) und zu eingeklappten Expertenparametern (`advanced`).
- **Lokale und GitHub-Quellen (`templates/sources.py`)**:
  - **`LocalTemplateLoader`**: Liest Vorlagen direkt aus einem Verzeichnis des Dateisystems (Standard: `templates/`).
  - **`GitHubTemplateLoader`**: Löst die angegebene Referenz (`ref`: Branch, Tag oder Commit-SHA) über die GitHub-API in einen 40-stelligen Commit-SHA auf, lädt das Repository-Archiv als Tarball (maximal 100 MB) herunter und entpackt es unter `<TEMPLATES_CACHE_DIR>/<source>/<sha>/`. Ist die GitHub-API bei einem späteren Reload nicht erreichbar, verwendet der Loader automatisch den zuletzt zwischengespeicherten Snapshot weiter.
- **Dynamische Quellenverwaltung (`templates/source_service.py`)**:
  - Administratoren (`skip-admins`) können zur Laufzeit über `/api/template-sources` neue GitHub-Repositories hinzufügen, aktualisieren oder entfernen, woraufhin der Katalog sofort neu eingelesen wird.

---

### 3. Deployment-Engine und App-Sharing (`deploy/`)

- **Renderer (`deploy/render.py`)**:
  - Validiert Benutzereingaben, löst `${parameters.*}`-, `${app.*}`- und `${components.*}`-Referenzen auf, berechnet Ingress-Hostnamen und übersetzt ein `AppTemplate` in `ComponentPlan`- und `ClaimPlan`-Objekte.
- **Kubernetes-Orchestrierung (`deploy/service.py`)**:
  - Nutzt die offizielle Python-Bibliothek `kubernetes` (`CustomObjectsApi`, `ApiextensionsV1Api`, `CoreV1Api`).
  - Ermittelt dynamisch die aktive API-Version der von KRO bereitgestellten `Application`-CRD (`kro.run`).
  - Führt vor dem Anlegen einen Dry-Run für alle Komponenten aus, erstellt bei Bedarf den persönlichen Namespace `user-<username>`, legt die `Application`- und `CapabilityClaim`-Ressourcen mit `ownerReferences` an und rollt Teil-Erstellungen im Fehlerfall automatisch zurück.
- **App-Sharing**:
  - Jede Anwendung wird in Authentik durch eine Gruppe `app-<namespace>-<name>` repräsentiert.
  - Über die `/members`-Endpunkte kann der Owner weitere Benutzer zur Gruppe hinzufügen oder entfernen.

---

### 4. S3-Objektspeicher und Dateifreigaben (`storage/`)

Der `StorageService` (`apps/skip-api/storage/service.py`) kapselt den Zugriff auf den zentralen S3-Bucket (Standard: `skip-storage`) über `boto3`:

```mermaid
flowchart LR
    API["StorageService (skip-api)"]

    subgraph Bucket["S3-Bucket (skip-storage)"]
        HomeA["home/alice/<br/>(Persönlicher Bereich Alice)"]
        HomeB["home/bob/<br/>(Persönlicher Bereich Bob)"]
        Shares["_shares/&lt;share_id&gt;.json<br/>(Zentrales Freigaberegister)"]
    end

    Browser["Browser (Client)"]

    API -->|1. Prüft Pfad & _shares/| Shares
    API -->|2. Listet / Verwaltet Objekte| HomeA
    API -->|3. Signiert SigV4 Presigned URL| Browser
    Browser -->|4. Direkter Up-/Download per Presigned URL| HomeA
```

- **Mandanten-Isolation über Home-Präfixe**:
  - Jeder Benutzer arbeitet isoliert unter dem S3-Schlüsselpräfix `home/<username>/`.
  - Leere Ordner werden in S3 durch eine leere Marker-Datei `.keep` abgebildet, die in Dateilisten und Größenberechnungen ausgeblendet wird.
- **Dateifreigaben (`_shares/`)**:
  - Gibt ein Benutzer eine Datei oder einen Ordner frei (`POST /api/storage/shares`), legt `StorageService` ein JSON-Dokument unter `_shares/<share_id>.json` im S3-Bucket ab.
  - Das Dokument speichert `owner`, den relativen `path`, berechtigte Benutzer (`target_users`), berechtigte Gruppen (`target_groups`) sowie die Berechtigungsstufe (`read` oder `read_write`).
- **Zweistufiger S3-Client für Presigned URLs**:
  - Für direkte Dateiübertragungen (`GET /api/storage/presigned-url`) prüft `check_access()` zunächst, ob der Aufrufer der Besitzer des Home-Verzeichnisses, ein Administrator oder Empfänger einer passenden Freigabe ist.
  - Da der clusterinterne S3-Endpunkt (`S3_ENDPOINT_URL`) vom öffentlich erreichbaren Endpunkt (`S3_PUBLIC_ENDPOINT_URL`) abweichen kann, nutzt `StorageService` einen separaten Presigned-Client, damit die AWS-SigV4-Signatur exakt auf den vom Browser aufgerufenen Hostnamen ausgestellt wird.

---

### 5. Self-Service Teams (`teams/`)

Der `TeamService` (`apps/skip-api/teams/service.py`) ermöglicht es Benutzern, ohne Administrator-Eingriff eigene Arbeitsgruppen zu erstellen:

- **Namenskonvention**: Jedes Team erhält automatisch das Präfix `team-` (z. B. `team-ki-forschung`).
- **Speicherung in Authentik**: Teams werden als Authentik-Gruppen mit den Attributen `managed_by: "skip-platform"`, `type: "team"`, `owner: "<username>"` und `description` angelegt.
- **Berechtigungsregeln**:
  - Nur der Team-Owner oder Mitglieder von `skip-admins` dürfen neue Mitglieder hinzufügen, andere Mitglieder entfernen oder das Team auflösen.
  - Jedes reguläre Teammitglied darf das Team jederzeit selbstständig verlassen (`DELETE /api/teams/{team_name}/members/{eigener_username}`).
  - Ist Authentik in einer lokalen Testumgebung nicht konfiguriert, fällt `TeamService` automatisch auf einen In-Memory-Speicher zurück.

---

## Konfiguration (Umgebungsvariablen)

| Umgebungsvariable | Standardwert | Beschreibung |
| :--- | :--- | :--- |
| `SKIP_ENV` | *(leer)* | Bei `local` ist der Entwicklungs-Fallback über den Header `X-User` aktiv |
| `OIDC_ISSUER_URL` | *(leer)* | URL des Authentik OIDC-Providers (z. B. `http://auth.localhost:8080/application/o/skip-platform/`) |
| `OIDC_JWKS_URL` | `<OIDC_ISSUER_URL>/jwks/` | Endpunkt zum Abruf der öffentlichen Signaturschlüssel |
| `AUTHENTIK_API_URL` | *(aus Issuer abgeleitet)* | Basis-URL der Authentik REST-API für Gruppen- und Benutzersuche |
| `AUTHENTIK_API_TOKEN` | *(leer)* | API-Token für administrative Aufrufe gegen Authentik |
| `ALLOWED_NAMESPACES` | `default,team-data,team-ops` | Kommagetrennte Liste freigeschalteter Gruppen- bzw. Team-Namespaces |
| `TEMPLATES_DIR` | `templates` | Pfad zum lokalen Standardverzeichnis für `AppTemplate`-Definitionen |
| `TEMPLATE_SOURCES` | *(leer)* | Kommagetrennte Kurznotation für Quellen (`local:<pfad>`, `github:<owner>/<repo>@<ref>#<pfad>`) |
| `TEMPLATE_SOURCES_FILE` | *(leer)* | Pfad zu einer YAML-Konfigurationsdatei mit Template-Quellen |
| `TEMPLATES_CACHE_DIR` | `/tmp/skip-templates` | Lokales Cache-Verzeichnis für heruntergeladene GitHub-Tarballs |
| `GITHUB_TEMPLATES_TOKEN` | *(leer)* | Optionales GitHub Personal Access Token für private Template-Repositories |
| `CAPABILITY_TYPES` | `llm-access,vector-db` | Vom Cluster unterstützte Capability-Typen (Validierung beim Rendering) |
| `APPS_DOMAIN` | `infrastructure.localhost` | Basis-Domain für die Ingress-Hostnamen bereitgestellter Anwendungen |
| `APPS_INGRESS_CLASS` | `traefik` | Zu verwendende Kubernetes `ingressClassName` |
| `APPS_SCHEME` | `http` | URL-Schema für generierte Anwendungs-Links (`http` oder `https`) |
| `APPS_PUBLIC_PORT` | `8080` | Öffentlicher Port für generierte Anwendungs-Links (leer bei Standardport 80/443) |
| `MAX_APPS_PER_USER` | `10` | Maximale Anzahl eigener Anwendungen pro Nicht-Admin-Benutzer |
| `MAX_CPU_PER_APP` | `8` | Maximales CPU-Limit pro Anwendung |
| `MAX_MEMORY_PER_APP` | `32Gi` | Maximales Memory-Limit pro Anwendung |
| `ALLOWED_CAPABILITY_CLASSES` | *(alle)* | Optionale Einschränkung erlaubter Capability-Klassen |
| `S3_ENDPOINT_URL` | *(leer)* | Clusterinterne URL des S3-kompatiblen Objektspeichers |
| `S3_PUBLIC_ENDPOINT_URL` | `<S3_ENDPOINT_URL>` | Externe S3-URL zur Signierung von Presigned URLs für den Browser |
| `S3_ACCESS_KEY` / `S3_SECRET_KEY` | *(leer)* | Zugangsdaten für den S3-Objektspeicher |
| `S3_BUCKET_NAME` | `skip-storage` | Name des zentralen S3-Buckets |
